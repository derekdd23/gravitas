"""The web page's API: signing in to Lucid, the page password, and refusing changes from other websites."""

import asyncio
import base64
import time
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

for name in ("LUCID_USERNAME", "LUCID_PASSWORD", "WEB_PASSWORD", "WEB_USERNAME", "NTFY_TOKEN"):
    os.environ.pop(name, None)
os.environ["TZ"] = "America/Denver"

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import test_lucid  # noqa: E402  (swaps in the fake Lucid API)
from app.main import Context  # noqa: E402
from app.web import make_app  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def basic(user, pw):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


async def main():
    folder = tempfile.mkdtemp()
    ctx = Context(folder)
    client = TestClient(TestServer(make_app(ctx)))
    await client.start_server()
    try:
        r = await client.get("/api/settings")
        d = await r.json()
        check("no page password: settings open", r.status == 200 and not d["account"]["web_password_on"])
        check("time zones listed", "America/New_York" in d["timezones"])

        r = await client.post("/api/settings", json={"home_rate": 0.3}, headers={"Sec-Fetch-Site": "cross-site"})
        check("change from another website refused", r.status == 403 and ctx.settings["home_rate"] != 0.3, r.status)
        r = await client.post("/api/settings", json={"home_rate": 0.3}, headers={"Origin": "http://evil.example"})
        check("change with a foreign Origin refused", r.status == 403, r.status)
        r = await client.post("/api/settings", json={"home_rate": 0.2109}, headers={"Sec-Fetch-Site": "same-origin"})
        check("change from this page saved", r.status == 200 and ctx.settings["home_rate"] == 0.2109, r.status)
        r = await client.post("/api/settings", json={"timezone": "Nowhere/Land"})
        check("bad value answered with an error", r.status == 400 and (await r.json())["bad"] == ["timezone"])

        test_lucid.MODE["password_ok"] = False
        r = await client.post("/api/account", json={"username": "me@example.com", "password": "wrong", "region": "us"})
        check("wrong Lucid password refused and not saved", r.status == 400 and not ctx.settings.secret("lucid_username"))
        test_lucid.MODE["password_ok"] = True
        r = await client.post("/api/account", json={"username": "me@example.com", "password": "Zq7-secret-pw", "region": "us"})
        check("too many sign-ins in a row slowed down", r.status == 429, r.status)
        ctx.last_sign_in = 0
        r = await client.post("/api/account", json={"username": "me@example.com", "password": "Zq7-secret-pw", "region": "us"})
        check("Lucid sign-in from the page", r.status == 200 and ctx.settings.secret("lucid_password") == "Zq7-secret-pw", await r.text())
        car = await ctx.lucid.fetch()
        check("car read after signing in", car is not None and ctx.lucid.state == "ok", ctx.lucid.state)
        d = await (await client.get("/api/car")).json()
        check("Car page: every field", len(d["fields"]) > 200 and d["ts"], len(d["fields"]))
        d = await (await client.get("/api/raw")).json()
        check("Raw data: the latest car reply", d["call"] == "GetUserVehicles" and d["data"]["user_vehicle_data"])
        check("Raw data never offers the sign-in reply", all(c["call"] != "Login" for c in d["calls"]))
        stored = json.dumps(ctx.db.q("SELECT * FROM kv")) + "".join(
            open(os.path.join(folder, "raw", n)).read() for n in os.listdir(os.path.join(folder, "raw")))
        check("sign-in tokens are never stored", "refresh_token" not in stored and "Login" not in os.listdir(os.path.join(folder, "raw")))
        r = await client.get("/api/raw?call=Login")
        check("asking for the sign-in reply is refused", r.status == 404, r.status)
        r = await client.get("/api/settings")
        text = await r.text()
        d = json.loads(text)
        check("page shows who is signed in, never the password",
              d["account"]["lucid_username"] == "me@example.com" and d["account"]["lucid_password_saved"] and "Zq7-secret-pw" not in text)
        ctx.last_sign_in = 0
        r = await client.post("/api/account", json={"username": "me@example.com", "password": "", "region": "eu"})
        check("same account, empty password keeps the saved one", r.status == 200 and ctx.settings["lucid_region"] == "eu")

        r = await client.post("/api/page-password", json={"username": "alex", "password": "short"})
        check("too-short page password refused", r.status == 400)
        r = await client.post("/api/page-password", json={"username": "alex", "password": "correct horse"})
        check("page password turned on", r.status == 200)
        r = await client.get("/api/settings")
        check("now the page needs the password", r.status == 401, r.status)
        r = await client.get("/api/settings", headers=basic("alex", "wrong"))
        check("wrong password refused", r.status == 401, r.status)
        r = await client.get("/healthz")
        check("health check works without the password", r.status == 200)
        saved = ctx.next_check, ctx.last_round
        ctx.next_check, ctx.last_round = time.time() - 1500, time.time() - 1800
        r = await client.get("/healthz")
        check("health check says unhealthy when the reading loop is stuck", r.status == 503, r.status)
        ctx.next_check, ctx.last_round = saved
        auth = basic("alex", "correct horse")
        r = await client.get("/api/settings", headers=auth)
        check("right password lets you in", r.status == 200, r.status)
        r = await client.post("/api/page-password", json={"current": "nope", "password": "new password 1"}, headers=auth)
        check("changing it needs the current password", r.status == 403, r.status)
        r = await client.post("/api/page-password", json={"current": "correct horse", "username": "alex",
                                                          "password": "new password 1"}, headers=auth)
        check("page password changed", r.status == 200)
        r = await client.get("/api/settings", headers=auth)
        check("old password stops working at once", r.status == 401, r.status)
        auth = basic("alex", "new password 1")
        r = await client.post("/api/page-password", json={"current": "new password 1", "off": True}, headers=auth)
        check("page password turned off", r.status == 200 and (await client.get("/api/settings")).status == 200)

        tid = ctx.db.insert("trips", {"start_ts": 1, "end_ts": 2, "start_odo": 1, "end_odo": 2}) \
            if hasattr(ctx.db, "insert") else None
        if tid is None:
            ctx.db.run("INSERT INTO trips (start_ts, end_ts, start_odo, end_odo) VALUES (1, 2, 1, 2)")
            tid = ctx.db.one("SELECT max(id) AS id FROM trips")["id"]
        ctx.db.run("INSERT INTO samples (ts, trip_id, odo) VALUES (1.5, ?, 1.5)", tid)
        r = await client.delete(f"/api/trips/{tid}", headers={"Sec-Fetch-Site": "cross-site"})
        check("deleting a trip from another website is refused", r.status == 403, r.status)
        r = await client.delete(f"/api/trips/{tid}")
        check("trip deleted, its readings kept", r.status == 200 and not ctx.db.one("SELECT id FROM trips WHERE id=?", tid)
              and ctx.db.one("SELECT trip_id FROM samples WHERE ts=1.5")["trip_id"] is None, r.status)
        r = await client.delete(f"/api/trips/{tid}")
        check("deleting a trip that's gone says so", r.status == 404, r.status)

        r = await client.post("/api/account/signout")
        check("sign out from the page", r.status == 200 and ctx.lucid.state == "no_password"
              and not ctx.settings.secret("lucid_username"))
        r = await client.get("/api/config")
        cfg = await r.json()
        check("map: OpenStreetMap by default, darkened", "tile.openstreetmap.org" in cfg["map_tiles"] and cfg["map_darken"])
        await client.post("/api/settings", json={"carto_key": "abc123"})
        cfg = await (await client.get("/api/config")).json()
        check("map: CARTO's dark map with a key", cfg["map_tiles"].endswith("?key=abc123") and not cfg["map_darken"], cfg["map_tiles"])
        check("page lets the tile server see which site asks", r.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin")

        # the 3D car's files, served as scripts (browsers refuse modules with any other type)
        import re
        src = open(os.path.join(os.path.dirname(__file__), "..", "app", "static", "car3d.js")).read()
        vendor = re.search(r"from '\./(vendor/three-[0-9.]+\.min\.js)'", src).group(1)
        for path in ("/static/car3d.js", "/static/" + vendor):
            r = await client.get(path)
            check(f"{path} is served as a script", r.status == 200 and "javascript" in r.headers.get("Content-Type", ""),
                  (r.status, r.headers.get("Content-Type")))
        exported = (await (await client.get("/static/" + vendor)).text()).rsplit("export", 1)[-1]
        wanted = [n.strip() for n in re.search(r"import\s*\{([^}]*)\}", src).group(1).split(",") if n.strip()]
        check("the trimmed three.js has everything the 3D car imports", all(re.search(r"\b" + n + r"\b", exported) for n in wanted),
              [n for n in wanted if not re.search(r"\b" + n + r"\b", exported)])
    finally:
        await ctx.lucid._close()
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
    print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
    sys.exit(1 if FAILS else 0)
