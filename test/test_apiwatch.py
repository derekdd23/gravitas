"""The API watcher: shapes without values, learning, each kind of change, GitHub issues without values, its page."""

import asyncio
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

for name in ("LUCID_USERNAME", "LUCID_PASSWORD", "GITHUB_TOKEN", "GRAVITAS_DATA"):
    os.environ.pop(name, None)

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402
from lucidmotors.gen import login_session_pb2  # noqa: E402

import test_lucid  # noqa: E402  (swaps in the fake Lucid API)
from apiwatch.main import Watcher  # noqa: E402
from apiwatch.shape import shape  # noqa: E402
from apiwatch.watch import Watch  # noqa: E402
from apiwatch.web import make_app  # noqa: E402

FAILS = []
PRIVATE = ["SAMPLEVIN00000001", "39.73", "-104.99", "SAMPLE-EMA", "a@b.c"]


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def with_unknown(msg, raw):
    """A copy of msg with extra raw protobuf bytes (fields the library doesn't define) appended."""
    return type(msg).FromString(msg.SerializeToString() + raw)


def reply_with(car):
    r = login_session_pb2.GetUserVehiclesResponse()
    r.user_vehicle_data.append(car)
    return r


BASE = test_lucid.CAR
# state field 200 = a message holding field 1 (varint 5) and field 2 (fixed32), like Lucid's field 31
NEW_STATE = with_unknown(BASE.state, bytes([0xC2, 0x0C, 0x07, 0x08, 0x05, 0x15, 0x00, 0x00, 0x80, 0x3F]))
# state field 201 = a text string, which must not be opened up as if it were a message
TEXT_STATE = with_unknown(BASE.state, bytes([0xCA, 0x0C, 0x03]) + b"abc")


def car_with(state):
    car = type(BASE)()
    car.CopyFrom(BASE)
    car.state.CopyFrom(state)
    return car


# ---------------------------------------------------------------- shapes
fields, enums = shape("GetUserVehicles", reply_with(BASE))
names = {f["name"] for f in fields.values()}
check("known fields named by the library", "user_vehicle_data[].state.battery.remaining_range" in names, sorted(names)[:5])
check("shape keys are field numbers", all(k.startswith("GetUserVehicles:/1") for k in fields))
fields2, _ = shape("GetUserVehicles", reply_with(car_with(NEW_STATE)))
new = {k: v for k, v in fields2.items() if k not in fields}
check("unknown field and what's inside it found", {v["name"] for v in new.values()} == {
    "user_vehicle_data[].state.#200", "user_vehicle_data[].state.#200.#1", "user_vehicle_data[].state.#200.#2"},
      {v["name"] for v in new.values()})
check("unknown fields marked as unknown with their wire type",
      all(v["unknown"] for v in new.values()) and fields2["GetUserVehicles:/1/4/200/1"]["kind"] == "unknown varint")
fields3, _ = shape("GetUserVehicles", reply_with(car_with(TEXT_STATE)))
check("text isn't opened up as a message", not any("#201." in v["name"] for v in fields3.values()))
odd = car_with(BASE.state)
odd.state.gear_position = 99
_, enums = shape("GetUserVehicles", reply_with(odd))
check("enum value the library doesn't know", any(99 in v["values"] for v in enums.values()), enums)
blob = repr(fields) + repr(fields2)
check("shapes hold no values", not any(p in blob for p in PRIVATE))

# ---------------------------------------------------------------- learning and changes
w = Watch(None, learn_days=7, gone_hours=24, library="1.5.0")
t = time.time()
w.ok("GetUserVehicles", fields, {}, now=t)
w.ok("GetUserVehicles", fields2, {}, now=t + 60)
check("learning: new things are learned silently", w.finish(now=t + 60) is None and w.learning(t + 60))
w.state["learn_until"] = t + 100
w.ok("GetUserVehicles", fields3, {}, now=t + 200)
change = w.finish(now=t + 200)
check("after learning: a new unknown field is a change", change and change["groups"].get("unknown_field")
      and change["needs_issue"], change and change["groups"])
w.ok("GetUserVehicles", fields3, enums, now=t + 300)
change = w.finish(now=t + 300)
check("unknown enum value is a change", change and "unknown_enum" in change["groups"], change and change["groups"])
w.ok("GetUserVehicles", fields3, enums, now=t + 400)
check("the same thing isn't reported twice", w.finish(now=t + 400) is None)

# a field that was in every reply stops appearing
g = Watch(None, learn_days=0, gone_hours=24)
for i in range(25):
    g.ok("GetUserVehicles", fields2, {}, now=t + i * 600)
g.finish(now=t)
without = {k: v for k, v in fields2.items() if "#200" not in v["name"]}
for i in range(25, 40):
    g.ok("GetUserVehicles", without, {}, now=t + i * 600)
check("not called gone too soon (under 24 hours)", not any(f["gone"] for f in g.state["fields"].values()))
g.pending.clear()
for i in range(40, 60):
    g.ok("GetUserVehicles", without, {}, now=t + 86400 + i * 600)
change = g.finish(now=t + 90000)
check("a field that stops appearing is a change", change and len(change["groups"].get("gone", [])) == 3,
      change and change["groups"])
g.ok("GetUserVehicles", fields2, {}, now=t + 100000)
check("a field that comes back is noted (no issue)", g.finish(now=t + 100000)["needs_issue"] is False)

# the library learns to name a field: same key, not a new field
n = Watch(None, learn_days=0)
n.ok("GetUserVehicles", fields2, {}, now=t)
n.finish(now=t)
renamed = dict(fields2)
renamed["GetUserVehicles:/1/4/200/1"] = {"name": "user_vehicle_data[].state.range_info.miles", "kind": "int32", "unknown": False}
n.ok("GetUserVehicles", renamed, {}, now=t + 60)
change = n.finish(now=t + 60)
check("newly named field noted, not reported as new", change and list(change["groups"]) == ["named"]
      and not change["needs_issue"], change and change["groups"])

# calls that start failing
f = Watch(None, learn_days=0)
f.ok("GetCdrs", {}, {}, now=t)
for _ in range(5):
    f.failed("GetCdrs", "UNAVAILABLE", now=t)
check("network hiccups aren't changes", f.finish(now=t) is None)
for _ in range(3):
    f.failed("GetCdrs", "UNIMPLEMENTED", now=t)
change = f.finish(now=t)
check("a call that keeps failing is a change", change and "call_failing" in change["groups"], change and change["groups"])

# the GitHub issue text
title, body = Watch.issue_text(w.state["changes"][0])
check("issue title says what changed", title.startswith("Lucid API change: ") and "GetUserVehicles" in title, title)
check("issue lists the field", "state.#201" in body, body)
check("issue holds no values", not any(p in title + body for p in PRIVATE))


# ---------------------------------------------------------------- the watcher, end to end
async def end_to_end():
    import grpc
    from app.db import DB
    from app.lucid import Lucid
    from app.settings import Secrets, Settings

    folder, gravitas = tempfile.mkdtemp(), tempfile.mkdtemp()
    os.environ["GRAVITAS_DATA"] = gravitas
    os.environ["LEARN_DAYS"] = "7"
    watcher = Watcher(folder)
    watcher.check()
    check("no Gravitas data yet: says so", watcher.status == "no_source" and "/gravitas" in watcher.message)

    # Gravitas signs in and saves its replies
    settings = Settings(DB(os.path.join(gravitas, "t.db")), environ={"LUCID_USERNAME": "a@b.c", "LUCID_PASSWORD": "pw"},
                        secrets_store=Secrets(os.path.join(gravitas, "account.json")))
    lucid = Lucid(gravitas, settings)
    await lucid.fetch()
    await lucid.software_history()
    await lucid.charging_accounts()
    await lucid.charging_history()
    await lucid.sentry_events()
    await lucid.release_notes("3.7.3")
    saved = sorted(os.listdir(os.path.join(gravitas, "raw")))
    check("Gravitas saves the latest reply of each call, never the sign-in", "GetUserVehicles.json" in saved
          and "Login.json" not in saved and not any("refresh_token" in open(os.path.join(gravitas, "raw", n)).read()
                                                    for n in saved), saved)

    posted = []

    async def fake_post(title, body):
        posted.append((title, body))
        return f"https://github.com/example/gravitas/issues/{len(posted)}", None

    watcher.post_issue = fake_post
    logins = test_lucid.CALLS.count("Login")
    watcher.check()
    calls = set(watcher.watch.state["calls"])
    check("the watcher reads every saved reply", calls == {"GetUserVehicles", "GetOtaVersionHistory", "GetChargingAccountInfo",
                                                           "GetCdrs", "GetEvents", "GetDocumentInfo"}, calls)
    check("the watcher never signs in to Lucid", test_lucid.CALLS.count("Login") == logins and watcher.status == "ok",
          watcher.status)
    before = watcher.watch.state["calls"]["GetUserVehicles"]["ok"]
    watcher.check()
    check("the same reply isn't counted twice", watcher.watch.state["calls"]["GetUserVehicles"]["ok"] == before)

    watcher.watch.stop_learning()
    test_lucid.CAR = car_with(NEW_STATE)
    await lucid.fetch()
    watcher.check()
    await watcher.post_pending()
    check("without a token nothing is posted", not posted)
    watcher.secrets.set("github_token", "test-token")
    await watcher.post_pending()
    check("with a token the change becomes an issue", len(posted) == 1 and watcher.watch.state["changes"][-1]["issue"], posted)
    check("posted issue holds no values", posted and not any(p in posted[0][0] + posted[0][1] for p in PRIVATE))
    await watcher.post_pending()
    check("an issue is posted once", len(posted) == 1)

    # a call that keeps failing in Gravitas
    for _ in range(3):
        time.sleep(0.01)
        lucid._failed("GetCdrs", test_lucid.RpcError(grpc.StatusCode.UNIMPLEMENTED))
        watcher.check()
    check("a call that keeps failing is a change", any("call_failing" in c["groups"] for c in watcher.watch.state["changes"]))

    client = TestClient(TestServer(make_app(watcher)))
    await client.start_server()
    try:
        r = await client.get("/")
        text = await r.text()
        check("page shows the change", r.status == 200 and "state.#200" in text and "issues/1" in text)
        check("page shows no values or token", not any(p in text for p in PRIVATE) and "test-token" not in text)
        r = await client.post("/check", headers={"Sec-Fetch-Site": "cross-site"}, allow_redirects=False)
        check("changes from other websites refused", r.status == 403)
        r = await client.post("/check", headers={"Sec-Fetch-Site": "same-origin"}, allow_redirects=False)
        check("Check now works from the page", r.status == 303)
    finally:
        await client.close()
        await lucid._close()
        test_lucid.CAR = BASE


asyncio.run(end_to_end())
print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
