"""Phone alerts through ntfy, and place names for trips and charges."""

import asyncio
import time

import aiohttp

from .tracker import distance_m

PRIORITY = {"low": 2, "default": 3, "high": 4, "urgent": 5}
TAGS = {
    "charge_done": "zap", "charge_problem": "warning", "low": "battery", "plugin": "electric_plug",
    "unlocked": "unlock", "open": "door", "tire": "warning", "alarm": "rotating_light",
    "occupant": "rotating_light", "update": "arrow_down", "fault": "warning", "home": "house",
    "app": "warning", "test": "white_check_mark", "sentry": "rotating_light",
    "battery_warning": "battery", "keep_climate": "dog", "sentry_usb": "floppy_disk", "lights": "bulb",
}
USER_AGENT = "Gravitas/1.0 (self-hosted, read-only; +https://github.com/derekdd23/gravitas)"


class Notifier:
    def __init__(self, db, settings, http):
        self.db = db
        self.settings = settings
        self.http = http        # callable returning an aiohttp.ClientSession

    async def alert(self, key, title, body, level="default", attach=None):
        rule = "alarm" if key == "sentry" else key
        if key != "test" and not self.settings.alert_on(rule):
            return None
        sent, error = await self.send(key, title, body, level, attach)
        self.db.insert("alerts", {"ts": time.time(), "key": key, "title": title, "body": body,
                                  "level": level, "sent": int(sent), "error": error})
        print(f"[alert] {title} — {body} ({'sent' if sent else error})", flush=True)
        return sent, error

    async def send(self, key, title, body, level="default", attach=None):
        server, topic = self.settings["ntfy_server"], self.settings["ntfy_topic"]
        if not topic:
            return False, "No ntfy topic set"
        payload = {"topic": topic, "title": title, "message": body, "priority": PRIORITY.get(level, 3),
                   "tags": [TAGS.get(key, "car")]}
        if self.settings["app_url"]:
            payload["click"] = self.settings["app_url"]
        if attach:
            payload["attach"] = attach
            payload["filename"] = "sentry.jpg"
        headers = {"User-Agent": USER_AGENT}
        if self.settings["ntfy_token"]:
            headers["Authorization"] = "Bearer " + self.settings["ntfy_token"]
        try:
            async with self.http().post(server + "/", json=payload, headers=headers,
                                        timeout=aiohttp.ClientTimeout(total=20)) as reply:
                if reply.status >= 300:
                    return False, f"ntfy answered {reply.status}"
        except Exception as exc:
            return False, f"Couldn't reach ntfy ({type(exc).__name__})"
        return True, None


class Namer:
    """Names places: your saved places first, then OpenStreetMap if that's switched on."""

    def __init__(self, db, settings, http):
        self.db = db
        self.settings = settings
        self.http = http
        self.queue = asyncio.Queue()

    def schedule(self, kind, row_id):
        self.queue.put_nowait((kind, row_id))

    def saved_name(self, lat, lon):
        if lat is None or lon is None:
            return None
        home = self.settings["home"]
        if home and distance_m(lat, lon, home["lat"], home["lon"]) <= self.settings["home_radius_m"]:
            return "Home"
        best = None
        for place in self.db.q("SELECT * FROM places"):
            d = distance_m(lat, lon, place["lat"], place["lon"])
            if d <= (place["radius"] or 150) and (best is None or d < best[0]):
                best = (d, place["name"])
        return best[1] if best else None

    async def name(self, lat, lon):
        if lat is None or lon is None:
            return None
        saved = self.saved_name(lat, lon)
        if saved:
            return saved
        key = f"{lat:.4f},{lon:.4f}"
        row = self.db.one("SELECT name FROM geocache WHERE key=?", key)
        if row:
            return row["name"]
        if not self.settings["place_names"]:
            return None
        await asyncio.sleep(1.1)        # OpenStreetMap asks for at most one lookup a second
        try:
            async with self.http().get(
                    "https://nominatim.openstreetmap.org/reverse",
                    params={"format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lon:.6f}", "zoom": "18",
                            "addressdetails": "1"},
                    headers={"User-Agent": USER_AGENT}, timeout=aiohttp.ClientTimeout(total=20)) as reply:
                if reply.status != 200:
                    return None
                data = await reply.json()
        except Exception:
            return None
        name = pick_name(data)
        if name:
            self.db.run("INSERT OR REPLACE INTO geocache(key,name,ts) VALUES(?,?,?)", key, name, time.time())
        return name

    async def run(self):
        while True:
            kind, row_id = await self.queue.get()
            try:
                await self.fill(kind, row_id)
            except Exception as exc:
                print(f"[places] lookup failed: {type(exc).__name__}", flush=True)

    async def fill(self, kind, row_id):
        if kind == "trip":
            row = self.db.one("SELECT * FROM trips WHERE id=?", row_id)
            if not row:
                return
            changes = {}
            for end in ("start", "end"):
                name = await self.name(row[f"{end}_lat"], row[f"{end}_lon"])
                if name:
                    changes[f"{end}_place"] = name
            self.db.update("trips", row_id, changes)
        elif kind == "charge":
            row = self.db.one("SELECT * FROM charges WHERE id=?", row_id)
            if row and not row["place"]:
                name = await self.name(row["lat"], row["lon"])
                if name:
                    self.db.update("charges", row_id, {"place": name})

    def rename_all(self):
        """After a place is saved or Home moves: rename past trips and charges near it."""
        for row in self.db.q("SELECT id,start_lat,start_lon,end_lat,end_lon FROM trips"):
            changes = {}
            for end in ("start", "end"):
                name = self.saved_name(row[f"{end}_lat"], row[f"{end}_lon"])
                if name:
                    changes[f"{end}_place"] = name
            self.db.update("trips", row["id"], changes)
        for row in self.db.q("SELECT id,lat,lon,place FROM charges"):
            name = self.saved_name(row["lat"], row["lon"])
            changes = {"at_home": int(name == "Home")}
            if name:
                changes["place"] = name
            elif row["place"] == "Home":
                changes["place"] = None
                self.schedule("charge", row["id"])
            self.db.update("charges", row["id"], changes)


def pick_name(data):
    """A short, human name from an OpenStreetMap reverse lookup."""
    addr = data.get("address") or {}
    town = next((addr[k] for k in ("village", "town", "city", "suburb", "hamlet", "municipality", "county") if addr.get(k)), "")
    name = data.get("name") or ""
    if name and data.get("category") not in ("highway", "place", "boundary", "landuse"):
        return name
    road = addr.get("road") or ""
    if road:
        return f"{road}, {town}" if town else road
    return town or None
