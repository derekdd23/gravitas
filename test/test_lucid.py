"""Exercise the Lucid client with a fake API: sign-in, reads, refresh and the wait after a rejected password."""

import asyncio
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import grpc  # noqa: E402
from lucidmotors.gen import login_session_pb2, vehicle_state_service_pb2, sentry_service_pb2, charging_service_pb2  # noqa: E402

import app.lucid as lucid_mod  # noqa: E402
from app.lucid import RENEW_BEFORE  # noqa: E402
import sample  # noqa: E402
from app.db import DB  # noqa: E402
from app.settings import Secrets, Settings  # noqa: E402

CAR = sample.timeline()[0][1]
CALLS = []
MODE = {"password_ok": True}


class RpcError(grpc.aio.AioRpcError):
    def __init__(self, code, details=""):
        super().__init__(code, grpc.aio.Metadata(), grpc.aio.Metadata(), details)


class Svc:
    def __init__(self, handlers):
        self.h = handlers

    def __getattr__(self, name):
        async def call(request, *a, **k):
            CALLS.append(name)
            if name not in self.h:
                raise AssertionError(f"unexpected call {name}")
            return self.h[name](request)
        return call


def login(req):
    if not MODE["password_ok"]:
        raise RpcError(grpc.StatusCode.UNAUTHENTICATED, "invalid loginID or password")
    r = login_session_pb2.LoginResponse()
    r.session_info.id_token = "x"
    r.session_info.refresh_token = "y"
    r.session_info.expiry_time_sec = int(time.time()) + 3600
    r.user_profile.ema_id = "EMA1"
    return r


def vehicles(req):
    r = login_session_pb2.GetUserVehiclesResponse()
    r.user_vehicle_data.append(CAR)
    return r


def ota(req):
    r = vehicle_state_service_pb2.GetOtaVersionHistoryResponse()
    v = r.values.add()
    v.version, v.updateTime = "3.7.3", "2026-12-16T20:12:33.657272"
    return r


def doc(req):
    r = vehicle_state_service_pb2.GetDocumentInfoResponse()
    r.url = "https://example.invalid/notes"
    return r


def events(req):
    r = sentry_service_pb2.GetEventsResponse()
    e = r.events.add()
    e.event_id = "E1"
    e.recorded_at.FromDatetime(datetime.now(timezone.utc))
    m = e.media_list.add()
    m.media_download_url = "https://example.invalid/p.jpg"
    return r


def account(req):
    r = charging_service_pb2.GetChargingAccountInfoResponse()
    r.charging_account.valid_payment_method = False
    return r


def cdrs(req):
    r = charging_service_pb2.GetCdrsResponse()
    c = r.cdr.add()
    c.id = "C1"
    c.start_datetime.seconds = 1798677600
    c.total_energy = 30.1
    c.location.name = "Cranberry"
    c.location.operator.name = "Electrify America"
    return r


class FakeAPI:
    def __init__(self, region=None):
        self._login_service = Svc({"Login": login, "GetUserVehicles": vehicles, "GetNewJWTToken": login})
        self._vehicle_service = Svc({"GetOtaVersionHistory": ota, "GetDocumentInfo": doc})
        self._charging_service = Svc({"GetChargingAccountInfo": account, "GetCdrs": cdrs})
        self._sentry_service = Svc({"GetEvents": events})
        self._token_expiry_time = None

    def _save_session(self, sess):
        self._token_expiry_time = datetime.fromtimestamp(sess.expiry_time_sec, timezone.utc)

    async def authentication_refresh(self):
        CALLS.append("GetNewJWTToken")
        self._token_expiry_time = datetime.now(timezone.utc) + timedelta(hours=1)

    async def close(self):
        pass


lucid_mod.LucidAPI = FakeAPI
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def client(env):
    folder = tempfile.mkdtemp()
    settings = Settings(DB(os.path.join(folder, "t.db")), environ=env,
                        secrets_store=Secrets(os.path.join(folder, "account.json")))
    return lucid_mod.Lucid(folder, settings)


async def main():
    env = {"LUCID_USERNAME": "a@b.c", "LUCID_PASSWORD": "pw"}
    c = client(env)
    car = await c.fetch()
    check("signs in and reads the car", car is not None and c.state == "ok" and CALLS[:2] == ["Login", "GetUserVehicles"], CALLS)
    await c.fetch()
    check("reuses the session", CALLS.count("Login") == 1, CALLS)
    c.api._token_expiry_time = datetime.now(timezone.utc) + timedelta(minutes=4)
    await c.fetch()
    check("doesn't renew a session that still has minutes left", "GetNewJWTToken" not in CALLS, CALLS)
    c.api._token_expiry_time = datetime.now(timezone.utc) + timedelta(seconds=60)
    await c.fetch()
    check("renews the session in its last minute and a half", "GetNewJWTToken" in CALLS and CALLS.count("Login") == 1, CALLS)
    c.api._token_expiry_time = datetime.now(timezone.utc) + timedelta(seconds=30)
    before = CALLS.count("GetNewJWTToken")
    await c.keep_alive()
    check("keep-alive renews without reading the car", CALLS.count("GetNewJWTToken") == before + 1
          and CALLS[-1] == "GetNewJWTToken", CALLS[-3:])
    c.api._token_expiry_time = datetime.now(timezone.utc) + timedelta(minutes=4)
    before = CALLS.count("GetNewJWTToken")
    await c.keep_alive()
    check("keep-alive does nothing when it's not due", CALLS.count("GetNewJWTToken") == before)

    # waiting for the next check renews on the way
    import app.main as main_mod

    class Ctx:
        lucid = c
        wake = asyncio.Event()

    c.api._token_expiry_time = datetime.now(timezone.utc) + timedelta(seconds=RENEW_BEFORE + 1)
    before = CALLS.count("GetNewJWTToken")
    t0 = time.time()
    await main_mod.rest(Ctx, 2.5)
    check("a long wait renews the session in time", CALLS.count("GetNewJWTToken") == before + 1 and time.time() - t0 >= 2.4,
          (CALLS.count("GetNewJWTToken") - before, round(time.time() - t0, 1)))
    hist = await c.software_history()
    check("software history", hist and hist[0]["version"] == "3.7.3" and hist[0]["ts"], hist)
    notes = await c.release_notes("3.7.3")
    check("release notes link", notes and notes["url"].startswith("https://"), notes)
    ev = await c.sentry_events()
    check("sentry events", ev and ev[0]["id"] == "E1" and ev[0]["photo"], ev)
    acc = await c.charging_accounts()
    check("payment on file flag", acc == {"payment_on_file": False}, acc)
    rec = await c.charging_history()
    check("public charging records", rec and rec[0]["name"] == "Electrify America · Cranberry", rec)
    check("only read-only calls were made", set(CALLS) <= {"Login", "GetUserVehicles", "GetNewJWTToken", "GetOtaVersionHistory",
                                                           "GetDocumentInfo", "GetEvents", "GetChargingAccountInfo", "GetCdrs"}, set(CALLS))

    MODE["password_ok"] = False
    c2 = client(env)
    car = await c2.fetch()
    check("rejected password: no data, clear message", car is None and c2.state == "login_failed", c2.state)
    before = CALLS.count("Login")
    for _ in range(5):
        await c2.fetch()
    check("rejected password: waits instead of retrying", CALLS.count("Login") == before, CALLS.count("Login") - before)
    check("rejected password: next try in about 15 min", 800 < c2.next_try - time.time() < 1000, c2.next_try - time.time())
    MODE["password_ok"] = True
    c2.retry_now()
    car = await c2.fetch()
    check("try again now works after fixing it", car is not None and c2.state == "ok", c2.state)

    c3 = client({})
    await c3.fetch()
    check("not signed in: says so", c3.state == "no_password" and "Settings" in c3.message, c3.message)

    # signing in from the page
    MODE["password_ok"] = False
    result = await c.sign_in("a@b.c", "wrong", c.region)
    check("page sign-in with a wrong password is refused", result == "rejected")
    check("a refused sign-in keeps the working session", c.api is not None and (await c.fetch()) is not None)
    MODE["password_ok"] = True
    result = await c3.sign_in("new@b.c", "pw2", c3.region)
    check("page sign-in works", result == "ok" and c3.api is not None, result)
    c3.settings.set_lucid_account("new@b.c", "pw2")
    car = await c3.fetch()
    check("reads the car after signing in from the page", car is not None and c3.state == "ok", c3.state)
    await c3.sign_out()
    c3.settings.set_lucid_account("", "")
    check("sign out stops reading", c3.api is None and c3.state == "no_password" and (await c3.fetch()) is None)


if __name__ == "__main__":
    asyncio.run(main())
    print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
    sys.exit(1 if FAILS else 0)
