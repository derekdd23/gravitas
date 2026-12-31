"""The web page and the small JSON API behind it."""

import base64
import csv
import hmac
import io
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

from aiohttp import web

from .settings import LOCAL

STATIC = Path(__file__).parent / "static"
TRIP_COLS = ("id,start_ts,end_ts,start_odo,end_odo,start_kwh,end_kwh,start_soc,end_soc,start_place,end_place,"
             "max_speed,peak_kw,regen_kw,outside,modes,cost,start_lat,start_lon,end_lat,end_lon")


def local_start(kind, now=None):
    now = datetime.fromtimestamp(now or time.time(), LOCAL)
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
    password = os.environ.get("WEB_PASSWORD", "")
    username = os.environ.get("WEB_USERNAME", "").strip() or "gravitas"
    tiles = os.environ.get("MAP_TILE_URL", "").strip() or "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
    tile_credit = os.environ.get("MAP_ATTRIBUTION", "").strip() or (
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> '
        '&copy; <a href="https://carto.com/attributions">CARTO</a>')

    @web.middleware
    async def auth(request, handler):
        if password and request.path != "/healthz":
            expected = "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()
            given = request.headers.get("Authorization", "")
            if not hmac.compare_digest(given.encode(), expected.encode()):
                return web.Response(status=401, headers={"WWW-Authenticate": 'Basic realm="Gravitas"'},
                                    text=f"Password needed (user name: {username})")
        response = await handler(request)
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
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
        return web.json_response({"units": settings["units"], "currency": settings["currency"],
                                  "map_tiles": tiles, "map_attribution": tile_credit, "version": ctx.version})

    async def healthz(request):
        return web.json_response({"ok": True, "lucid": ctx.lucid.state})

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

    r.add_get("/api/trips", trips)
    r.add_get("/api/trips/{id}", trip)

    # ------------------------------------------------------------ charging
    async def charging(request):
        now = datetime.now(LOCAL)
        month = request.query.get("month") or now.strftime("%Y-%m")
        try:
            first = datetime.strptime(month + "-01", "%Y-%m-%d").replace(tzinfo=LOCAL)
        except ValueError:
            raise web.HTTPBadRequest(text="month must be YYYY-MM")
        nxt = (first + timedelta(days=32)).replace(day=1)
        rows = db.q("SELECT * FROM charges WHERE start_ts>=? AND start_ts<? ORDER BY start_ts DESC",
                    first.timestamp(), nxt.timestamp())
        months = list({datetime.fromtimestamp(m["start_ts"], LOCAL).strftime("%Y-%m")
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
            day = datetime.fromtimestamp(c["start_ts"], LOCAL).day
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
            g = groups.setdefault(datetime.fromtimestamp(t["start_ts"], LOCAL).strftime("%Y-%m"),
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
        return web.json_response({"settings": settings.public(), "status": status(),
                                  "places": db.q("SELECT * FROM places ORDER BY name"),
                                  "car_location": bool((db.get("latest") or {}).get("lat"))})

    async def set_settings(request):
        data = await body(request)
        old_home = settings["home"]
        settings.update(data)
        if settings["home"] != old_home or "home_radius_m" in data:
            ctx.namer.rename_all()
        return web.json_response({"settings": settings.public()})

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
                fmt = lambda ts: datetime.fromtimestamp(ts, LOCAL).strftime("%Y-%m-%d %H:%M") if ts else ""
                writer.writerow({"start_local": fmt(row["start_ts"]), "end_local": fmt(row["end_ts"]), **row})
        return web.Response(text=out.getvalue(), content_type="text/csv",
                            headers={"Content-Disposition": f'attachment; filename="gravitas-{what}.csv"'})

    r.add_get("/api/export/{what}.csv", export)
    return app
