"""Read-only connection to Lucid's app API.

Only these calls are ever made: Login, GetNewJWTToken (refresh), GetUserVehicles,
GetOtaVersionHistory, GetDocumentInfo (release notes), GetChargingAccountInfo,
GetCdrs (charging history) and GetEvents (Sentry). Nothing that wakes, unlocks,
opens or changes the car.
"""

import asyncio
import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import grpc
import lucidmotors

from .fields import keep
from lucidmotors import LucidAPI, NotificationChannelType, Region
from lucidmotors.gen import charging_service_pb2, login_session_pb2, sentry_service_pb2, vehicle_state_service_pb2

LOGIN_RETRY = [15 * 60, 60 * 60, 6 * 3600]     # after a rejected password: wait, then try again
NETWORK_RETRY = [60, 120, 300, 600, 900]
RENEW_BEFORE = 90       # seconds: Lucid's sessions last about 5 minutes, so renew in the last minute and a half


class Lucid:
    def __init__(self, data_dir, settings):
        self.settings = settings        # the sign-in, region and car come from Settings
        self.data_dir = data_dir
        self.lock = asyncio.Lock()
        self.api = None
        self.vehicle = None
        self.state = "starting"       # starting | ok | no_password | login_failed | offline | throttled
        self.message = ""
        self.last_ok = None
        self.problem_since = None
        self.login_failures = 0
        self.network_failures = 0
        self.next_try = 0
        self.ema_ids = []
        # The latest reply of each read-only call (never the sign-in), kept in raw/ in the data folder:
        # the Car page shows them, and the API watcher reads them instead of signing in itself.
        self.raw_dir = os.path.join(data_dir, "raw")
        self.renewals = 0
        self.raw = {}               # call -> {"ts", "b64"}
        self.errors = {}            # call -> {"code", "ts", "streak"} for calls that failed since their last success
        self._load_raw()

    def _load_raw(self):
        try:
            names = os.listdir(self.raw_dir)
        except OSError:
            return
        for name in names:
            try:
                with open(os.path.join(self.raw_dir, name)) as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if name == "errors.json":
                self.errors = data or {}
            elif name.endswith(".json"):
                self.raw[name[:-5]] = data

    def _write(self, name, data):
        try:
            os.makedirs(self.raw_dir, exist_ok=True)
            tmp = os.path.join(self.raw_dir, name + ".tmp")
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, os.path.join(self.raw_dir, name))
        except OSError as exc:
            print(f"[lucid] couldn't save {name}: {type(exc).__name__}", flush=True)

    def _keep(self, call, reply):
        if reply is None:
            return
        item = {"ts": time.time(), "b64": keep(reply)}
        self.raw[call] = item
        self._write(call + ".json", item)
        if self.errors.pop(call, None) is not None:
            self._write("errors.json", self.errors)

    def _failed(self, call, exc):
        code = exc.code().name if isinstance(exc, grpc.aio.AioRpcError) else type(exc).__name__
        if code == "INTERNAL" and "serializ" in (getattr(exc, "details", lambda: "")() or "").lower():
            code = "DECODE"
        e = self.errors.get(call) or {"streak": 0}
        self.errors[call] = {"code": code, "ts": time.time(), "streak": e["streak"] + 1}
        self._write("errors.json", self.errors)

    @property
    def username(self):
        return self.settings.secret("lucid_username")

    @property
    def password(self):
        return self.settings.secret("lucid_password")

    @property
    def region(self):
        return Region(self.settings["lucid_region"])

    @property
    def vin(self):
        return (self.settings["lucid_vin"] or "").upper()

    # ---------------------------------------------------------------- session
    def _device_id(self):
        path = os.path.join(self.data_dir, "device-id.txt")
        if os.path.exists(path):
            return open(path).read().strip()
        device_id = uuid.uuid4().hex[:12]
        with open(path, "w") as f:
            f.write(device_id)
        return device_id

    def _problem(self, state, message, retry_in):
        self.state, self.message = state, message
        self.problem_since = self.problem_since or time.time()
        self.next_try = time.time() + retry_in
        print(f"[lucid] {message} (next try in {int(retry_in / 60) or 1} min)", flush=True)

    async def _close(self):
        if self.api is not None:
            try:
                await self.api.close()
            except Exception:
                pass
        self.api = None

    async def _attempt(self, username, password, region):
        """Sign in. Returns (api, reply); raises grpc errors as they come."""
        api = LucidAPI(region=region)
        device_id = self._device_id()
        try:
            reply = await api._login_service.Login(login_session_pb2.LoginRequest(
                username=username, password=password,
                notification_channel_type=NotificationChannelType.NOTIFICATION_CHANNEL_FIREBASE,
                notification_device_token=device_id, os=login_session_pb2.Os.OS_IOS, locale="en_US",
                client_name=f"python-lucidmotors/{lucidmotors.__version__}", device_id=device_id))
        except BaseException:
            await api.close()
            raise
        api._save_session(reply.session_info)
        return api, reply

    def _signed_in(self, api, reply):
        self.api = api
        self.vehicle = None
        self.login_failures = 0
        self.next_try = 0
        self.ema_ids = [e for e in [reply.user_profile.ema_id] if e]
        print(f"[lucid] signed in (session good for {self._session_minutes()} min)", flush=True)

    def _session_minutes(self):
        expiry = getattr(self.api, "_token_expiry_time", None)
        return int((expiry - datetime.now(timezone.utc)).total_seconds() / 60) if expiry else "?"

    async def login(self):
        if not self.username or not self.password:
            self._problem("no_password", "Not signed in to Lucid yet. Open Settings to sign in.", 3600)
            return False
        await self._close()
        try:
            api, reply = await self._attempt(self.username, self.password, self.region)
        except grpc.aio.AioRpcError as exc:
            if exc.code() == grpc.StatusCode.UNAUTHENTICATED:
                wait = LOGIN_RETRY[min(self.login_failures, len(LOGIN_RETRY) - 1)]
                self.login_failures += 1
                self._problem("login_failed", "Lucid rejected the email or password", wait)
            else:
                self._net_problem(exc)
            return False
        except Exception as exc:
            self._net_problem(exc)
            return False
        self._signed_in(api, reply)
        return True

    async def sign_in(self, username, password, region):
        """Sign in with an email and password typed on the page. The current session keeps going
        if Lucid rejects them. Returns "ok", "rejected" or "offline"."""
        async with self.lock:
            try:
                api, reply = await self._attempt(username, password, region)
            except grpc.aio.AioRpcError as exc:
                if exc.code() == grpc.StatusCode.UNAUTHENTICATED:
                    return "rejected"
                return "offline"
            except Exception:
                return "offline"
            await self._close()
            self._signed_in(api, reply)
            self.state, self.message, self.problem_since = "starting", "Signed in. Reading the car…", None
            return "ok"

    async def sign_out(self):
        async with self.lock:
            await self._close()
            self.vehicle = None
            self.ema_ids = []
            self.problem_since = None
            self._problem("no_password", "Signed out of Lucid. Open Settings to sign in.", 3600)

    def _net_problem(self, exc):
        code = exc.code().name if isinstance(exc, grpc.aio.AioRpcError) else type(exc).__name__
        if code == "RESOURCE_EXHAUSTED":
            self._problem("throttled", "Lucid asked us to slow down", 600)
            return
        wait = NETWORK_RETRY[min(self.network_failures, len(NETWORK_RETRY) - 1)]
        self.network_failures += 1
        self._problem("offline", f"Can't reach Lucid ({code})", wait)

    async def ensure(self):
        if time.time() < self.next_try:
            return False
        if self.api is not None and self.api._token_expiry_time is not None:
            left = self.api._token_expiry_time - datetime.now(timezone.utc)
            if left > timedelta(seconds=RENEW_BEFORE):
                return True
            try:
                await self.api.authentication_refresh()
                self.renewals += 1
                return True
            except Exception as exc:
                code, details = (exc.args + (None, None))[:2] if exc.args else (None, None)
                code = getattr(code, "name", code) or type(exc).__name__
                print(f"[lucid] session renewal failed ({code}: {str(details or '')[:120]}), signing in again", flush=True)
        return await self.login()

    def renew_at(self):
        """When the session should be renewed (a Unix time), or None when there's no session."""
        expiry = getattr(self.api, "_token_expiry_time", None) if self.api is not None else None
        return expiry.timestamp() - RENEW_BEFORE if expiry else None

    async def keep_alive(self):
        """Renew the session in time, even when the next check of the car is later than the session lasts."""
        async with self.lock:
            due = self.renew_at()
            if due is not None and time.time() >= due and self.state != "no_password":
                await self.ensure()

    def retry_now(self):
        self.next_try = 0
        if self.state == "no_password" and self.username and self.password:
            self.state = "starting"
        self.login_failures = max(0, self.login_failures - 1)

    # ---------------------------------------------------------------- reads
    async def fetch(self):
        """The car's latest data, or None (with self.state saying why)."""
        async with self.lock:
            return await self._fetch()

    async def _fetch(self):
        if not await self.ensure():
            return None
        try:
            reply = await self.api._login_service.GetUserVehicles(login_session_pb2.GetUserVehiclesRequest())
        except grpc.aio.AioRpcError as exc:
            self._failed("GetUserVehicles", exc)
            if exc.code() == grpc.StatusCode.UNAUTHENTICATED:
                await self._close()     # session ended on Lucid's side; sign in again next time
                self._problem("offline", "Lucid ended the session; signing in again", 30)
            else:
                self._net_problem(exc)
            return None
        except Exception as exc:
            self._failed("GetUserVehicles", exc)
            self._net_problem(exc)
            return None
        self._keep("GetUserVehicles", reply)
        cars = list(reply.user_vehicle_data)
        if not cars:
            self._problem("offline", "No cars on this Lucid account", 3600)
            return None
        car = next((c for c in cars if self.vin and c.config.vin.upper() == self.vin), None)
        if car is None:
            gravity = [c for c in cars if "GRAVITY" in vehicle_state_service_pb2.Model.Name(c.config.model)] \
                if hasattr(vehicle_state_service_pb2, "Model") else []
            car = (gravity or cars)[0]
        self.vehicle = car
        self.state, self.message = "ok", ""
        self.last_ok = time.time()
        self.problem_since = None
        self.network_failures = 0
        if car.config.ema_id and car.config.ema_id not in self.ema_ids:
            self.ema_ids.append(car.config.ema_id)
        for acc in car.config.charging_accounts:
            if acc.ema_id and acc.ema_id not in self.ema_ids:
                self.ema_ids.append(acc.ema_id)
        return car

    async def _call(self, name, make):
        if self.api is None or self.vehicle is None:
            return None
        try:
            return await make()
        except Exception as exc:
            self._failed(name, exc)
            print(f"[lucid] {name} failed: {type(exc).__name__} {getattr(exc, 'details', lambda: '')()}", flush=True)
            return None

    async def software_history(self):
        v = self.vehicle
        reply = await self._call("GetOtaVersionHistory", lambda: self.api._vehicle_service.GetOtaVersionHistory(
            vehicle_state_service_pb2.GetOtaVersionHistoryRequest(vin=v.config.vin, offset=0, limit=50)))
        if reply is None:
            return None
        self._keep("GetOtaVersionHistory", reply)
        out = []
        for item in reply.values:
            when = None
            try:
                when = datetime.fromisoformat(item.updateTime[:26]).replace(tzinfo=timezone.utc).timestamp()
            except (ValueError, AttributeError):
                pass
            out.append({"version": item.version, "ts": when})
        return out

    async def release_notes(self, version):
        v = self.vehicle
        if v is None:
            return None
        names = ["GTY_RELEASE_NOTES_POST", "RELEASE_NOTES_POST"]
        enum = vehicle_state_service_pb2.GetDocumentInfoRequest.DESCRIPTOR.fields_by_name["document_type"].enum_type
        for name in names:
            value = enum.values_by_name.get("DOCUMENT_TYPE_" + name)
            if value is None:
                continue
            reply = await self._call("GetDocumentInfo", lambda: self.api._vehicle_service.GetDocumentInfo(
                vehicle_state_service_pb2.GetDocumentInfoRequest(
                    vehicle_id=v.vehicle_id, vin=v.config.vin, version=version, document_type=value.number)))
            if reply is not None and reply.url:
                self._keep("GetDocumentInfo", reply)
                return {"url": reply.url, "description": reply.info.description}
        return None

    async def charging_accounts(self):
        v = self.vehicle
        reply = await self._call("GetChargingAccountInfo", lambda: self.api._charging_service.GetChargingAccountInfo(
            charging_service_pb2.GetChargingAccountInfoRequest(vin=v.config.vin)))
        self._keep("GetChargingAccountInfo", reply)
        if reply is None or not reply.HasField("charging_account"):
            return None
        acc = reply.charging_account
        return {"payment_on_file": bool(acc.valid_payment_method)}

    async def charging_history(self, limit=20):
        """Lucid's records of public charging sessions (Electrify America and partners)."""
        out = []
        for ema_id in self.ema_ids:
            reply = await self._call("GetCdrs", lambda: self.api._charging_service.GetCdrs(
                charging_service_pb2.GetCdrsRequest(ema_id=ema_id, offset=0, limit=limit)))
            if reply is None:
                continue
            self._keep("GetCdrs", reply)
            for cdr in reply.cdr:
                loc = cdr.location
                out.append({
                    "id": cdr.id,
                    "start": cdr.start_datetime.seconds or None,
                    "stop": cdr.stop_datetime.seconds or None,
                    "kwh": cdr.total_energy,
                    "name": " · ".join(x for x in (loc.operator.name, loc.name or loc.city) if x),
                })
        return out

    async def sentry_events(self, days=3):
        v = self.vehicle
        request = sentry_service_pb2.GetEventsRequest(vehicle_id=v.vehicle_id, offset=0, limit=20)
        now = datetime.now(timezone.utc)
        request.start_time_utc.FromDatetime(now - timedelta(days=days))
        request.end_time_utc.FromDatetime(now)
        reply = await self._call("GetEvents", lambda: self.api._sentry_service.GetEvents(request))
        if reply is None:
            return None
        self._keep("GetEvents", reply)
        out = []
        for event in reply.events:
            photo = next((m.media_download_url for m in event.media_list if m.media_download_url), None)
            out.append({
                "id": event.event_id,
                "ts": event.recorded_at.seconds if event.HasField("recorded_at") else None,
                "type": sentry_service_pb2.EventType.Name(event.event_type).replace("EVENT_TYPE_", "").lower()
                if hasattr(sentry_service_pb2, "EventType") else str(event.event_type),
                "photo": photo,
            })
        return out
