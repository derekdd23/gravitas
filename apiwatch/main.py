"""Gravitas API watcher: a maintainer's tool that notices when Lucid changes what its API sends.

Run it next to Gravitas (same image, command `python -m apiwatch`). It signs in with the
Lucid account Gravitas uses (read from Gravitas's data folder, mounted read-only) or with
LUCID_USERNAME/LUCID_PASSWORD, makes the same read-only calls Gravitas makes, and keeps
only the shape of the replies. Changes show on its own page and, with a GitHub token,
open an issue in the repository.
"""

import asyncio
import json
import os
import signal
import time
from datetime import datetime, timedelta, timezone

import aiohttp
import grpc
import lucidmotors
from aiohttp import web
from lucidmotors.gen import charging_service_pb2, login_session_pb2, sentry_service_pb2, vehicle_state_service_pb2

from app.lucid import Lucid
from app.settings import REGIONS, Secrets

from .shape import shape
from .watch import Watch
from .web import make_app

VERSION = "1.0.0"
TRANSIENT = {"UNAVAILABLE", "DEADLINE_EXCEEDED", "RESOURCE_EXHAUSTED", "CANCELLED", "UNKNOWN", "ABORTED"}


def env_number(name, default, low, high):
    try:
        return min(max(float(os.environ.get(name, "") or default), low), high)
    except ValueError:
        return default


class Account:
    """The Lucid sign-in: LUCID_USERNAME/LUCID_PASSWORD, else the one saved by Gravitas."""

    def __init__(self, gravitas_dir):
        self.gravitas_dir = gravitas_dir

    def _gravitas(self):
        path = os.path.join(self.gravitas_dir, "account.json")
        try:
            with open(path) as f:
                return json.load(f) or {}
        except (OSError, ValueError):
            return {}

    def secret(self, key):
        env = {"lucid_username": "LUCID_USERNAME", "lucid_password": "LUCID_PASSWORD"}[key]
        value = os.environ.get(env, "")
        return value if value else (self._gravitas().get(key) or "")

    def source(self):
        if os.environ.get("LUCID_USERNAME") and os.environ.get("LUCID_PASSWORD"):
            return "LUCID_USERNAME and LUCID_PASSWORD"
        data = self._gravitas()
        return "Gravitas's saved sign-in" if data.get("lucid_username") and data.get("lucid_password") else None

    def __getitem__(self, key):
        if key == "lucid_region":
            region = (os.environ.get("LUCID_REGION") or "us").strip().lower()
            return region if region in REGIONS else "us"
        if key == "lucid_vin":
            return (os.environ.get("LUCID_VIN") or "").strip().upper()
        raise KeyError(key)


class WatchLucid(Lucid):
    """Gravitas's Lucid client, also keeping the sign-in reply so its shape can be checked."""

    login_reply = None

    def _signed_in(self, api, reply):
        super()._signed_in(api, reply)
        self.login_reply = reply


class Watcher:
    def __init__(self, data_dir):
        os.makedirs(data_dir, exist_ok=True)
        self.data_dir = data_dir
        self.version = VERSION
        self.library = lucidmotors.__version__
        self.check_minutes = env_number("CHECK_MINUTES", 10, 2, 720)
        self.extra_hours = env_number("EXTRA_HOURS", 6, 1, 168)
        self.watch = Watch(os.path.join(data_dir, "apiwatch.json"), learn_days=env_number("LEARN_DAYS", 7, 0, 90),
                           gone_hours=env_number("GONE_HOURS", 24, 1, 720), library=self.library)
        self.account = Account(os.environ.get("GRAVITAS_DATA", "/gravitas"))
        self.lucid = WatchLucid(data_dir, self.account)
        self.secrets = Secrets(os.path.join(data_dir, "secrets.json"))
        self.repo = (os.environ.get("GITHUB_REPO") or "derekdd23/gravitas").strip()
        self.wake = asyncio.Event()
        self.session = None
        self.last_check = None
        self.next_check = None
        self.next_extras = 0
        self.status = "starting"
        self.message = ""
        self.github_status = None
        self.post_issue = self._post_issue

    # ------------------------------------------------------------ GitHub
    def token(self):
        if self.secrets.has("github_token"):
            return self.secrets.get("github_token") or ""
        return (os.environ.get("GITHUB_TOKEN") or "").strip()

    def token_source(self):
        if self.secrets.has("github_token"):
            return "this page" if self.secrets.get("github_token") else None
        return "GITHUB_TOKEN in .env" if os.environ.get("GITHUB_TOKEN") else None

    def _headers(self):
        return {"Authorization": "Bearer " + self.token(), "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28", "User-Agent": f"gravitas-apiwatch/{VERSION}"}

    async def _post_issue(self, title, body):
        """Returns (url, None) or (None, error)."""
        base = f"https://api.github.com/repos/{self.repo}"
        async with self.session.post(base + "/labels", headers=self._headers(), json={
                "name": "lucid-api", "color": "5b8def", "description": "A change in what Lucid's API sends"}) as r:
            pass        # 201 made, 422 already there; anything else shows up on the issue call below
        async with self.session.post(base + "/issues", headers=self._headers(),
                                     json={"title": title[:250], "body": body, "labels": ["lucid-api"]}) as r:
            data = await r.json(content_type=None)
            if r.status == 201:
                return data.get("html_url"), None
            return None, f"GitHub answered {r.status}: {(data or {}).get('message', '')}"[:200]

    async def check_token(self):
        if not self.token():
            return "No token set"
        async with self.session.get(f"https://api.github.com/repos/{self.repo}", headers=self._headers()) as r:
            if r.status == 200:
                data = await r.json()
                if not data.get("has_issues", True):
                    return f"The token works, but issues are turned off for {self.repo}"
                return f"The token can reach {self.repo}"
            return f"GitHub answered {r.status}: check the token and that it has access to {self.repo}"

    async def post_pending(self):
        if not self.token():
            return
        for change in self.watch.state["changes"]:
            if change.get("needs_issue") and not change.get("issue"):
                if change.get("issue_tries", 0) >= 5:
                    continue
                title, body = Watch.issue_text(change)
                try:
                    url, error = await self.post_issue(title, body)
                except Exception as exc:
                    url, error = None, f"Couldn't reach GitHub ({type(exc).__name__})"
                change["issue"], change["issue_error"] = url, error
                change["issue_tries"] = change.get("issue_tries", 0) + (0 if url else 1)
                print(f"[apiwatch] issue: {url or error}", flush=True)
                self.watch.save()

    # ------------------------------------------------------------ Lucid
    async def call(self, name, make):
        """Make one read-only call and record its shape (or why it failed). Returns the reply or None."""
        async with self.lucid.lock:
            if not await self.lucid.ensure():
                self.status, self.message = self.lucid.state, self.lucid.message
                return None
            try:
                reply = await make(self.lucid.api)
            except grpc.aio.AioRpcError as exc:
                code = exc.code().name
                if code == "INTERNAL" and "serializ" in (exc.details() or "").lower():
                    code = "DECODE"
                if code == "UNAUTHENTICATED":
                    await self.lucid._close()        # sign in again next time
                elif code not in TRANSIENT:
                    self.watch.failed(name, code)
                print(f"[apiwatch] {name} failed: {code}", flush=True)
                return None
            except Exception as exc:
                print(f"[apiwatch] {name} failed: {type(exc).__name__}", flush=True)
                return None
        self.status, self.message = "ok", ""
        if self.lucid.login_reply is not None:
            fields, enums = shape("Login", self.lucid.login_reply)
            self.watch.ok("Login", fields, enums)
            self.lucid.login_reply = None
        fields, enums = shape(name, reply)
        self.watch.ok(name, fields, enums)
        return reply

    async def check(self):
        if not self.account.source():
            self.status = "no_password"
            self.message = "Waiting for a Lucid sign-in: sign in on Gravitas's Settings page, or set LUCID_USERNAME and LUCID_PASSWORD."
            self.lucid.next_try = 0
            return
        reply = await self.call("GetUserVehicles", lambda api: api._login_service.GetUserVehicles(
            login_session_pb2.GetUserVehiclesRequest()))
        self.last_check = time.time()
        if reply is not None and reply.user_vehicle_data and time.time() >= self.next_extras:
            await self.extras(reply)
            self.next_extras = time.time() + self.extra_hours * 3600
        change = self.watch.finish()
        if change:
            print(f"[apiwatch] change {change['id']}: {', '.join(change['groups'])}", flush=True)

    async def extras(self, reply):
        cars = list(reply.user_vehicle_data)
        car = next((c for c in cars if self.account["lucid_vin"] and c.config.vin.upper() == self.account["lucid_vin"]), cars[0])
        vin, vehicle_id = car.config.vin, car.vehicle_id
        ota = await self.call("GetOtaVersionHistory", lambda api: api._vehicle_service.GetOtaVersionHistory(
            vehicle_state_service_pb2.GetOtaVersionHistoryRequest(vin=vin, offset=0, limit=50)))
        await self.call("GetChargingAccountInfo", lambda api: api._charging_service.GetChargingAccountInfo(
            charging_service_pb2.GetChargingAccountInfoRequest(vin=vin)))
        ema_ids = {e for e in self.lucid.ema_ids if e}
        ema_ids |= {car.config.ema_id} if car.config.ema_id else set()
        ema_ids |= {a.ema_id for a in car.config.charging_accounts if a.ema_id}
        for ema_id in sorted(ema_ids):
            await self.call("GetCdrs", lambda api, e=ema_id: api._charging_service.GetCdrs(
                charging_service_pb2.GetCdrsRequest(ema_id=e, offset=0, limit=20)))
        request = sentry_service_pb2.GetEventsRequest(vehicle_id=vehicle_id, offset=0, limit=20)
        now = datetime.now(timezone.utc)
        request.start_time_utc.FromDatetime(now - timedelta(days=7))
        request.end_time_utc.FromDatetime(now)
        await self.call("GetEvents", lambda api: api._sentry_service.GetEvents(request))
        version = ota.values[0].version if ota is not None and len(ota.values) else ""
        enum = vehicle_state_service_pb2.GetDocumentInfoRequest.DESCRIPTOR.fields_by_name["document_type"].enum_type
        doc_type = enum.values_by_name.get("DOCUMENT_TYPE_GTY_RELEASE_NOTES_POST") or \
            enum.values_by_name.get("DOCUMENT_TYPE_RELEASE_NOTES_POST")
        if version and doc_type is not None:
            await self.call("GetDocumentInfo", lambda api: api._vehicle_service.GetDocumentInfo(
                vehicle_state_service_pb2.GetDocumentInfoRequest(vehicle_id=vehicle_id, vin=vin, version=version,
                                                                 document_type=doc_type.number)))

    async def loop(self):
        while True:
            try:
                await self.check()
                await self.post_pending()
            except Exception as exc:
                import traceback
                traceback.print_exc()
                print(f"[apiwatch] check failed: {type(exc).__name__}: {exc}", flush=True)
            wait = self.check_minutes * 60
            if self.status not in ("ok", "starting", "no_password") and self.lucid.next_try > time.time():
                wait = max(wait, self.lucid.next_try - time.time())
            self.next_check = time.time() + wait
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=wait)
            except asyncio.TimeoutError:
                pass
            self.wake.clear()


async def main():
    watcher = Watcher(os.environ.get("DATA_DIR", "/data"))
    port = int(os.environ.get("PORT", "8790"))
    watcher.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
    runner = web.AppRunner(make_app(watcher), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    print(f"[apiwatch] Gravitas API watcher {VERSION} on port {port} (python-lucidmotors {watcher.library})", flush=True)
    task = asyncio.create_task(watcher.loop())
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass
    await stop.wait()
    task.cancel()
    await watcher.lucid._close()
    await watcher.session.close()
    await runner.cleanup()
