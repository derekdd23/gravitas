"""The web page and the small JSON API behind it."""

import base64
import binascii
import csv
import io
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from aiohttp import web

from .fields import CALLS, SECTIONS, flatten, parse, to_raw
from .settings import REGIONS, local_zone, zone_names

STATIC = Path(__file__).parent / "static"
TRIP_COLS = ("id,start_ts,end_ts,start_odo,end_odo,start_kwh,end_kwh,start_soc,end_soc,start_place,end_place,"
             "max_speed,peak_kw,regen_kw,outside,modes,cost,start_lat,start_lon,end_lat,end_lon")


def local_start(kind, now=None):
    now = datetime.fromtimestamp(now or time.time(), local_zone())
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if kind == "week":
        return (day - timedelta(days=6)).timestamp()
    if kind == "month":
        return day.replace(day=1).timestamp()
    if kind == "year":
        return day.replace(month=1, day=1).timestamp()
    return 0


def trip_stats(rows):
    done = [r for r in rows if r["end_ts"]]
    km = sum((r["end_odo"] or 0) - (r["start_odo"] or 0) for r in done)
    kwh_rows = [r for r in done if r["start_kwh"] is not None and r["end_kwh"] is not None]
    kwh = sum(r["start_kwh"] - r["end_kwh"] for r in kwh_rows)
    kwh_km = sum((r["end_odo"] or 0) - (r["start_odo"] or 0) for r in kwh_rows)
    return {"count": len(done), "km": km, "secs": sum(r["end_ts"] - r["start_ts"] for r in done),
            "kwh": kwh, "kwh_km": kwh_km, "cost": sum(r["cost"] or 0 for r in done)}


def charge_cost(row):
    return row["cost_manual"] if row.get("cost_manual") is not None else row.get("cost")


def make_app(ctx):
    db, settings = ctx.db, ctx.settings
    verified = {}           # Authorization header -> settings.auth_version it was checked against

    def password_ok(request):
        if not settings.web_password_on():
            return True
        header = request.headers.get("Authorization", "")
        if verified.get(header) == settings.auth_version:
            return True
        if not header.startswith("Basic "):
            return False
        try:
            user, _, given = base64.b64decode(header[6:]).decode("utf-8").partition(":")
        except (binascii.Error, UnicodeDecodeError):
            return False
        if user != settings.web_username() or not settings.check_web_password(given):
            return False
        if len(verified) > 50:
            verified.clear()
        verified[header] = settings.auth_version
        return True

    def same_site(request):
        """Changes may only come from this page itself, not from another website open in the browser."""
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        site = request.headers.get("Sec-Fetch-Site")
        if site is not None:
            return site in ("same-origin", "none")
        origin = request.headers.get("Origin")
        return origin is None or (origin != "null" and urlparse(origin).netloc == request.host)

    @web.middleware
    async def auth(request, handler):
        if request.path != "/healthz":
            if not password_ok(request):
                return web.Response(status=401, headers={"WWW-Authenticate": 'Basic realm="Gravitas", charset="UTF-8"'},
                                    text=f"Password needed (user name: {settings.web_username()})")
            if not same_site(request):
                return web.json_response({"error": "Changes have to come from the Gravitas page itself"}, status=403)
        response = await handler(request)
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers.setdefault("X-Frame-Options", "DENY")
        # map tile servers (OpenStreetMap's) need to see which site asks for tiles
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    app = web.Application(middlewares=[auth])
    r = app.router

    async def body(request):
        try:
            return await request.json()
        except Exception:
            return {}

    def status():
        mode, interval = ctx.interval()
        lucid = ctx.lucid
        return {"state": lucid.state, "message": lucid.message, "last_ok": lucid.last_ok, "mode": mode,
                "interval": interval, "next_check": ctx.next_check, "version": ctx.version,
                "problem_since": lucid.problem_since}

    def open_charge():
        ch = ctx.tracker.state.get("charge")
        if not ch:
            return None
        return {"id": ch["id"], "start_ts": ch["start"]["ts"], "start_soc": ch["start"].get("soc"),
                "added": ch["added"], "cost": ch["cost"], "at_home": ch["at_home"], "max_kw": ch.get("max_kw")}

    def open_trip():
        trip = ctx.tracker.state.get("trip")
        if not trip:
            return None
        return {"id": trip["id"], "start_ts": trip["start"]["ts"],
                "km": (trip["last"].get("odo") or 0) - (trip["start"].get("odo") or 0)}

    def place_now(s):
        if not s or s.get("lat") is None:
            return None
        name = ctx.namer.saved_name(s["lat"], s["lon"])
        if name:
            return name
        row = db.one("SELECT name FROM geocache WHERE key=?", f"{s['lat']:.4f},{s['lon']:.4f}")
        return row["name"] if row else None

    # ------------------------------------------------------------ pages
    stamp = f"{ctx.version}-{int(max(p.stat().st_mtime for p in STATIC.iterdir()))}"
    page = (STATIC / "index.html").read_text().replace("{{v}}", stamp)

    async def index(request):
        return web.Response(text=page, content_type="text/html", headers={"Cache-Control": "no-cache"})

    async def config(request):
        tiles, credit, darken = settings.map_style()
        return web.json_response({"units": settings["units"], "currency": settings["currency"],
                                  "map_tiles": tiles, "map_attribution": credit, "map_darken": darken,
                                  "version": ctx.version, "signed_in": bool(settings.secret("lucid_username"))})

    async def healthz(request):
        """Unhealthy (503) if the loop that reads the car hasn't finished a round in far longer than it should."""
        late = time.time() - max(ctx.last_round, (ctx.next_check or 0)) if ctx.next_check else 0
        ok = late < 600
        return web.json_response({"ok": ok, "lucid": ctx.lucid.state,
                                  "checking": "on time" if ok else f"{int(late / 60)} min late"}, status=200 if ok else 503)

    r.add_get("/", index)
    r.add_get("/healthz", healthz)
    r.add_get("/api/config", config)
    r.add_static("/static", STATIC)

    # ------------------------------------------------------------ overview
    async def overview(request):
        s = db.get("latest")
        week_from = local_start("week")
        week = db.q(f"SELECT {TRIP_COLS} FROM trips WHERE start_ts>=? AND end_ts IS NOT NULL", week_from)
        week_charges = db.q("SELECT * FROM charges WHERE start_ts>=?", week_from)
        stats = trip_stats(week)
        stats["charge_cost"] = sum(charge_cost(c) or 0 for c in week_charges)
        return web.json_response({
            "status": status(), "s": s, "car": db.get("car"), "place": place_now(s),
            "week": {"from": week_from, **stats},
            "trips": db.q(f"SELECT {TRIP_COLS} FROM trips WHERE end_ts IS NOT NULL ORDER BY start_ts DESC LIMIT 5"),
            "last_charge": db.one("SELECT * FROM charges WHERE end_ts IS NOT NULL ORDER BY start_ts DESC LIMIT 1"),
            "charging": open_charge(), "driving": open_trip(),
            "alerts": db.q("SELECT * FROM alerts ORDER BY ts DESC LIMIT 4"),
            "home_set": bool(settings["home"]), "units": settings["units"], "home_rate": settings["home_rate"],
            "tou": settings["tou"], "app_url_set": bool(settings["app_url"]),
        })

    r.add_get("/api/overview", overview)

    # ------------------------------------------------------------ trips
    async def trips(request):
        kind = request.query.get("range", "week")
        offset = int(request.query.get("offset", "0") or 0)
        since = local_start(kind)
        rows = db.q(f"SELECT {TRIP_COLS} FROM trips WHERE start_ts>=? AND end_ts IS NOT NULL ORDER BY start_ts DESC",
                    since)
        return web.json_response({"range": kind, "from": since, "stats": trip_stats(rows),
                                  "trips": rows[offset:offset + 50], "more": len(rows) > offset + 50,
                                  "units": settings["units"], "driving": open_trip()})

    async def trip(request):
        row_id = int(request.match_info["id"])
        row = db.one(f"SELECT {TRIP_COLS} FROM trips WHERE id=?", row_id)
        if not row:
            raise web.HTTPNotFound()
        points = db.q("SELECT ts,lat,lon,speed,batt_kw,soc,elev,outside FROM samples WHERE trip_id=? ORDER BY ts",
                      row_id)
        return web.json_response({"trip": row, "points": points, "units": settings["units"]})

    async def trip_delete(request):
        """Delete a trip (its readings stay, no longer tied to a trip)."""
        row_id = int(request.match_info["id"])
        if (ctx.tracker.state.get("trip") or {}).get("id") == row_id:
            return web.json_response({"error": "That trip is still going. Delete it once it has ended."}, status=400)
        if not db.one("SELECT id FROM trips WHERE id=?", row_id):
            raise web.HTTPNotFound()
        db.run("UPDATE samples SET trip_id=NULL WHERE trip_id=?", row_id)
        db.run("DELETE FROM trips WHERE id=?", row_id)
        return web.json_response({"ok": True})

    r.add_get("/api/trips", trips)
    r.add_get("/api/trips/{id}", trip)
    r.add_delete("/api/trips/{id}", trip_delete)

    # ------------------------------------------------------------ charging
    async def charging(request):
        now = datetime.now(local_zone())
        month = request.query.get("month") or now.strftime("%Y-%m")
        try:
            first = datetime.strptime(month + "-01", "%Y-%m-%d").replace(tzinfo=local_zone())
        except ValueError:
            raise web.HTTPBadRequest(text="month must be YYYY-MM")
        nxt = (first + timedelta(days=32)).replace(day=1)
        rows = db.q("SELECT * FROM charges WHERE start_ts>=? AND start_ts<? ORDER BY start_ts DESC",
                    first.timestamp(), nxt.timestamp())
        months = list({datetime.fromtimestamp(m["start_ts"], local_zone()).strftime("%Y-%m")
                       for m in db.q("SELECT start_ts FROM charges")})
        stats = {"count": len(rows), "kwh": 0.0, "cost": 0.0, "home_kwh": 0.0, "home_cost": 0.0,
                 "public_kwh": 0.0, "public_cost": 0.0}
        by_day = {}
        for c in rows:
            kwh, cost = c["added_kwh"] or 0, charge_cost(c) or 0
            side = "home" if c["at_home"] else "public"
            stats["kwh"] += kwh
            stats["cost"] += cost
            stats[side + "_kwh"] += kwh
            stats[side + "_cost"] += cost
            day = datetime.fromtimestamp(c["start_ts"], local_zone()).day
            by_day.setdefault(day, {"home": 0.0, "public": 0.0})[side] += kwh
        days = (nxt - first).days
        car = db.get("car") or {}
        last_dc = db.one("SELECT * FROM charges WHERE energy_type='dc' AND end_ts IS NOT NULL ORDER BY start_ts DESC LIMIT 1")
        return web.json_response({
            "month": month, "months": sorted(set(months + [now.strftime("%Y-%m")]), reverse=True),
            "stats": stats, "by_day": [{"day": d, **by_day.get(d, {"home": 0, "public": 0})} for d in range(1, days + 1)],
            "sessions": rows, "now": open_charge(), "accounts": car.get("accounts", []), "ea_plan": car.get("ea_plan"),
            "ea_pnc": car.get("ea_pnc"), "payment": db.get("accounts_extra"), "last_dc": last_dc,
            "home_rate": settings["home_rate"], "tou": settings["tou"], "public_rate": settings["public_rate"],
            "home_set": bool(settings["home"]), "units": settings["units"],
        })

    async def charge(request):
        row_id = int(request.match_info["id"])
        row = db.one("SELECT * FROM charges WHERE id=?", row_id)
        if not row:
            raise web.HTTPNotFound()
        curve = db.q("SELECT ts,charge_kw,soc FROM samples WHERE charge_id=? ORDER BY ts", row_id)
        return web.json_response({"charge": row, "curve": curve, "units": settings["units"]})

    async def charge_edit(request):
        row_id = int(request.match_info["id"])
        data = await body(request)
        changes = {}
        if "cost" in data:
            value = data["cost"]
            changes["cost_manual"] = None if value in (None, "") else max(0.0, float(value))
        if data.get("place"):
            changes["place"] = str(data["place"])[:80]
        db.update("charges", row_id, changes)
        return web.json_response({"ok": True})

    r.add_get("/api/charging", charging)
    r.add_get("/api/charges/{id}", charge)
    r.add_post("/api/charges/{id}", charge_edit)

    # ------------------------------------------------------------ health
    async def health(request):
        s = db.get("latest") or {}
        daily = db.q("SELECT * FROM daily ORDER BY day")
        groups = {}
        for t in db.q("SELECT start_ts,start_odo,end_odo,start_kwh,end_kwh,outside FROM trips "
                      "WHERE end_ts IS NOT NULL AND start_kwh IS NOT NULL AND end_kwh IS NOT NULL"):
            g = groups.setdefault(datetime.fromtimestamp(t["start_ts"], local_zone()).strftime("%Y-%m"),
                                  {"km": 0.0, "kwh": 0.0, "temps": [], "trips": 0})
            g["km"] += (t["end_odo"] or 0) - (t["start_odo"] or 0)
            g["kwh"] += t["start_kwh"] - t["end_kwh"]
            g["trips"] += 1
            if t["outside"] is not None:
                g["temps"].append(t["outside"])
        monthly = [{"month": m, "km": g["km"], "kwh": g["kwh"], "trips": g["trips"],
                    "outside": sum(g["temps"]) / len(g["temps"]) if g["temps"] else None}
                   for m, g in sorted(groups.items())]
        return web.json_response({"s": s, "daily": daily, "monthly": monthly[-12:], "software": db.get("software") or [],
                                  "units": settings["units"]})

    r.add_get("/api/health", health)

    async def release_notes(request):
        version = request.query.get("version", "")
        notes = ctx.release_notes.get(version)
        if not notes or time.time() - notes["at"] > 3000:
            found = await ctx.lucid.release_notes(version)
            if found:
                notes = ctx.release_notes[version] = {**found, "at": time.time()}
        if not notes:
            return web.Response(status=404, text="Lucid didn't return release notes for this version.")
        raise web.HTTPFound(notes["url"])

    r.add_get("/api/release-notes", release_notes)

    # ------------------------------------------------------------ car: every field, and the raw replies
    def current_car():
        item = ctx.lucid.raw.get("GetUserVehicles")
        reply = parse("GetUserVehicles", item)
        if reply is None or not reply.user_vehicle_data:
            return None, item
        cars = list(reply.user_vehicle_data)
        vin = (ctx.lucid.vehicle.config.vin if ctx.lucid.vehicle is not None else "") or settings["lucid_vin"]
        car = next((c for c in cars if vin and c.config.vin.upper() == vin.upper()), cars[0])
        return car, item

    async def car_fields(request):
        car, item = current_car()
        if car is None:
            return web.json_response({"fields": [], "sections": SECTIONS, "ts": None, "status": status(),
                                      "units": settings["units"]})
        return web.json_response({"fields": flatten(car), "sections": SECTIONS, "ts": item["ts"],
                                  "car_ts": car.state.last_updated_ms / 1000 if car.state.last_updated_ms else None,
                                  "status": status(), "units": settings["units"]})

    async def raw(request):
        call = request.query.get("call") or "GetUserVehicles"
        calls = [{"call": c, "label": label, "ts": (ctx.lucid.raw.get(c) or {}).get("ts")} for c, (label, _) in CALLS.items()]
        if call not in CALLS:
            raise web.HTTPNotFound(text="Unknown call")
        item = ctx.lucid.raw.get(call)
        reply = parse(call, item)
        return web.json_response({"call": call, "label": CALLS[call][0], "ts": item["ts"] if item else None,
                                  "data": to_raw(reply) if reply is not None else None, "calls": calls})

    r.add_get("/api/car", car_fields)
    r.add_get("/api/raw", raw)

    # ------------------------------------------------------------ alerts and settings
    async def alerts(request):
        return web.json_response({"recent": db.q("SELECT * FROM alerts ORDER BY ts DESC LIMIT 50"),
                                  "settings": settings.public()})

    async def alert_test(request):
        result = await ctx.notifier.alert("test", "Gravitas test", "Alerts from your car will look like this.",
                                          "default")
        sent, error = result or (False, "Not sent")
        return web.json_response({"sent": sent, "error": error})

    async def get_settings(request):
        return web.json_response({"settings": settings.public(), "account": settings.account(), "status": status(),
                                  "places": db.q("SELECT * FROM places ORDER BY name"),
                                  "car_location": bool((db.get("latest") or {}).get("lat")),
                                  "car": db.get("car"), "timezones": zone_names()})

    async def set_settings(request):
        data = await body(request)
        if not isinstance(data, dict):
            return web.json_response({"error": "Expected settings"}, status=400)
        old_home, old_radius = settings["home"], settings["home_radius_m"]
        bad = settings.update(data)
        if settings["home"] != old_home or settings["home_radius_m"] != old_radius:
            ctx.namer.rename_all()
        if bad:
            return web.json_response({"error": "That value isn't valid, so it wasn't saved", "bad": bad,
                                      "settings": settings.public()}, status=400)
        return web.json_response({"settings": settings.public()})

    async def sign_in(request):
        """Sign in to Lucid with the email and password typed on the Settings page."""
        data = await body(request)
        username = str(data.get("username") or "").strip()[:200]
        password = str(data.get("password") or "")[:200]
        region = str(data.get("region") or settings["lucid_region"]).strip().lower()
        if not username:
            return web.json_response({"error": "Type the email you use for the Lucid app"}, status=400)
        if not password:
            if username != settings.secret("lucid_username") or not settings.secret("lucid_password"):
                return web.json_response({"error": "Type your Lucid password"}, status=400)
            password = settings.secret("lucid_password")      # same account, keep the saved password
        if region not in REGIONS:
            return web.json_response({"error": "Pick a region"}, status=400)
        if time.time() - ctx.last_sign_in < 10:
            return web.json_response({"error": "Wait a few seconds before trying again"}, status=429)
        ctx.last_sign_in = time.time()
        from lucidmotors import Region
        result = await ctx.lucid.sign_in(username, password, Region(region))
        if result == "rejected":
            return web.json_response({"error": "Lucid rejected that email or password. Nothing was changed."}, status=400)
        settings.set_lucid_account(username, password)
        settings.update({"lucid_region": region})
        ctx.wake.set()
        if result == "offline":
            ctx.lucid.retry_now()
            return web.json_response({"ok": True, "warning": "Saved, but Lucid couldn't be reached to check it. "
                                                             "Gravitas keeps trying by itself."})
        return web.json_response({"ok": True})

    async def sign_out(request):
        settings.set_lucid_account("", "")
        await ctx.lucid.sign_out()
        return web.json_response({"ok": True})

    async def set_page_password(request):
        """Set, change or turn off the password for this page."""
        data = await body(request)
        if settings.web_password_on() and not settings.check_web_password(str(data.get("current") or "")):
            return web.json_response({"error": "The current password isn't right"}, status=403)
        if data.get("off"):
            settings.set_web_password(settings.web_username(), "")
            return web.json_response({"ok": True})
        password = str(data.get("password") or "")
        username = str(data.get("username") or "").strip() or settings.web_username()
        if len(password) < 8:
            return web.json_response({"error": "Use at least 8 characters"}, status=400)
        if ":" in username:
            return web.json_response({"error": "The user name can't contain a colon"}, status=400)
        settings.set_web_password(username, password)
        return web.json_response({"ok": True})

    async def set_home(request):
        data = await body(request)
        if data.get("clear"):
            settings.update({"home": None})
        else:
            s = db.get("latest") or {}
            if s.get("lat") is None:
                return web.json_response({"error": "The car hasn't reported its location yet"}, status=400)
            settings.update({"home": {"lat": s["lat"], "lon": s["lon"]}})
        ctx.namer.rename_all()
        return web.json_response({"settings": settings.public()})

    async def add_place(request):
        data = await body(request)
        name = str(data.get("name") or "").strip()[:60]
        if not name:
            return web.json_response({"error": "Give the place a name"}, status=400)
        try:
            lat, lon = float(data["lat"]), float(data["lon"])
        except (KeyError, TypeError, ValueError):
            return web.json_response({"error": "Missing location"}, status=400)
        if name.lower() == "home":
            settings.update({"home": {"lat": lat, "lon": lon}})
        else:
            db.insert("places", {"name": name, "lat": lat, "lon": lon, "radius": 150})
        ctx.namer.rename_all()
        return web.json_response({"ok": True})

    async def delete_place(request):
        db.run("DELETE FROM places WHERE id=?", int(request.match_info["id"]))
        return web.json_response({"ok": True})

    async def recalc(request):
        """Apply the current prices to past sessions and trips (sessions with a typed-in cost keep it)."""
        for c in db.q("SELECT id,start_ts,end_ts,added_kwh,at_home FROM charges WHERE end_ts IS NOT NULL"):
            mid = (c["start_ts"] + c["end_ts"]) / 2
            rate = settings.rate_at(mid) if c["at_home"] else settings["public_rate"]
            db.update("charges", c["id"], {"cost": round((c["added_kwh"] or 0) * rate, 2)})
        for t in db.q("SELECT id,end_ts,start_kwh,end_kwh FROM trips WHERE end_ts IS NOT NULL AND start_kwh IS NOT NULL"):
            used = max((t["start_kwh"] or 0) - (t["end_kwh"] or 0), 0)
            db.update("trips", t["id"], {"cost": round(used * settings.rate_at(t["end_ts"]), 2)})
        return web.json_response({"ok": True})

    async def refresh(request):
        ctx.wake.set()
        return web.json_response({"ok": True})

    async def retry_login(request):
        ctx.lucid.retry_now()
        ctx.wake.set()
        return web.json_response({"ok": True})

    r.add_get("/api/alerts", alerts)
    r.add_post("/api/alerts/test", alert_test)
    r.add_get("/api/settings", get_settings)
    r.add_post("/api/settings", set_settings)
    r.add_post("/api/home", set_home)
    r.add_post("/api/places", add_place)
    r.add_delete("/api/places/{id}", delete_place)
    r.add_post("/api/recalculate", recalc)
    r.add_post("/api/refresh", refresh)
    r.add_post("/api/login/retry", retry_login)
    r.add_post("/api/account", sign_in)
    r.add_post("/api/account/signout", sign_out)
    r.add_post("/api/page-password", set_page_password)

    # ------------------------------------------------------------ export
    async def export(request):
        what = request.match_info["what"]
        if what == "trips":
            rows = db.q(f"SELECT {TRIP_COLS} FROM trips WHERE end_ts IS NOT NULL ORDER BY start_ts")
        elif what == "charges":
            rows = db.q("SELECT * FROM charges WHERE end_ts IS NOT NULL ORDER BY start_ts")
        else:
            raise web.HTTPNotFound()
        out = io.StringIO()
        if rows:
            writer = csv.DictWriter(out, fieldnames=["start_local", "end_local", *rows[0].keys()])
            writer.writeheader()
            for row in rows:
                fmt = lambda ts: datetime.fromtimestamp(ts, local_zone()).strftime("%Y-%m-%d %H:%M") if ts else ""
                writer.writerow({"start_local": fmt(row["start_ts"]), "end_local": fmt(row["end_ts"]), **row})
        return web.Response(text=out.getvalue(), content_type="text/csv",
                            headers={"Content-Disposition": f'attachment; filename="gravitas-{what}.csv"'})

    r.add_get("/api/export/{what}.csv", export)
    return app
