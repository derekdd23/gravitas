"""Settings.

Everything can be changed on the web page. Environment variables (your .env file) give
the starting values: a setting changed on the page wins over .env, and "Reset" on the page
goes back to the .env value (or the built-in default).

Passwords and tokens (your Lucid sign-in, the ntfy token, the page password) are kept in
account.json in the data folder, readable only by the app, and are never sent back to the
browser. The page password is stored as a salted hash.
"""

import hashlib
import hmac
import html
import json
import os
import re
import secrets
from datetime import datetime
from functools import lru_cache
from html.parser import HTMLParser
from zoneinfo import ZoneInfo, available_timezones

DEFAULT_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
DEFAULT_TILE_CREDIT = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
# with a free CARTO key (carto.com/basemaps/apikey) the default map is CARTO's dark one instead
CARTO_TILES = "https://basemaps.cartocdn.com/rastertiles/dark_all/{z}/{x}/{y}{r}.png?key="
CARTO_CREDIT = ('&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors '
                '&copy; <a href="https://carto.com/attributions">CARTO</a>')
REGIONS = {"us": "United States and Canada", "eu": "Europe", "me": "Middle East", "sa": "Saudi Arabia"}


@lru_cache(maxsize=1)
def zone_names():
    return sorted(available_timezones() | {"UTC"})


def _zone(name):
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo("UTC")


_LOCAL = [_zone(os.environ.get("TZ") or "UTC")]


def local_zone():
    """The time zone used for days, weeks, months and the night price (the Time zone setting)."""
    return _LOCAL[0]


ALERTS = [
    # key, label, on by default
    ("charge_done", "Charging finishes", True),
    ("charge_problem", "Charging stops early or fails", True),
    ("low", "Battery drops below {low_below}%", True),
    ("plugin", "Not plugged in at home by {plugin_hour_text} with less than {plugin_below}%", True),
    ("unlocked", "Car is left unlocked for {unlocked_minutes} minutes", True),
    ("open", "A door, window, frunk or liftgate is left open for {open_minutes} minutes", True),
    ("tire", "A tire is below {tire_below_psi} psi, or the car warns about a tire", True),
    ("alarm", "The alarm or Sentry is triggered", True),
    ("occupant", "The car detects someone left inside", True),
    ("update", "A software update is ready or installed", True),
    ("fault", "The car reports a battery or powertrain fault or message", True),
    ("battery_warning", "The car warns that the battery is critically low or about battery health", True),
    ("keep_climate", "Keep Climate (pet or camp mode) switches off or is limited", True),
    ("sentry_usb", "Sentry can't record: USB drive full or faulty", True),
    ("lights", "Headlights or hazard lights are left on for {open_minutes} minutes while parked", True),
    ("home", "Car arrives at or leaves home", False),
    ("app", "This app can't reach Lucid", True),
]

DEFAULTS = {
    "units": "us",
    "currency": "$",
    "timezone": "UTC",
    "home_rate": 0.17,
    "tou": False,
    "offpeak_rate": 0.10,
    "offpeak_start": 23,
    "offpeak_end": 7,
    "public_rate": 0.48,
    "home": None,              # {"lat": .., "lon": ..}
    "home_radius_m": 150,
    "place_names": True,
    "ntfy_server": "https://ntfy.sh",
    "ntfy_topic": "",
    "app_url": "",
    "alerts": {key: on for key, _, on in ALERTS},
    "low_below": 20,
    "plugin_below": 50,
    "plugin_hour": 21,
    "unlocked_minutes": 10,
    "open_minutes": 10,
    "tire_below_psi": 36,
    "poll_drive": 30,
    "poll_charge": 60,
    "poll_awake": 60,
    "poll_asleep": 180,
    "trip_stop_seconds": 150,
    "sentry_minutes": 15,
    "keep_detail_days": 730,
    "lucid_region": "us",
    "lucid_vin": "",
    "map_tiles": DEFAULT_TILES,
    "map_attribution": DEFAULT_TILE_CREDIT,
    "carto_key": "",
}

LIMITS = {
    "home_rate": (0, 50), "offpeak_rate": (0, 50), "public_rate": (0, 50),
    "offpeak_start": (0, 23), "offpeak_end": (0, 23), "home_radius_m": (30, 2000),
    "low_below": (1, 90), "plugin_below": (1, 100), "plugin_hour": (12, 23),
    "unlocked_minutes": (1, 240), "open_minutes": (1, 240), "tire_below_psi": (15, 60),
    "poll_drive": (15, 300), "poll_charge": (30, 600), "poll_awake": (30, 600), "poll_asleep": (60, 1800),
    "trip_stop_seconds": (60, 1800), "sentry_minutes": (0, 1440), "keep_detail_days": (30, 36500),
}

# setting -> environment variable that gives its starting value
ENV = {
    "units": "UNITS",
    "currency": "CURRENCY",
    "timezone": "TZ",
    "home_rate": "ELECTRICITY_PRICE",
    "offpeak_rate": "NIGHT_PRICE",
    "offpeak_start": "NIGHT_START",
    "offpeak_end": "NIGHT_END",
    "public_rate": "PUBLIC_CHARGING_PRICE",
    "home_radius_m": "HOME_RADIUS_METERS",
    "place_names": "PLACE_NAMES",
    "ntfy_server": "NTFY_SERVER",
    "ntfy_topic": "NTFY_TOPIC",
    "app_url": "APP_URL",
    "low_below": "LOW_BATTERY_PERCENT",
    "plugin_below": "PLUGIN_REMINDER_PERCENT",
    "plugin_hour": "PLUGIN_REMINDER_HOUR",
    "unlocked_minutes": "UNLOCKED_MINUTES",
    "open_minutes": "OPEN_MINUTES",
    "tire_below_psi": "TIRE_LOW_PSI",
    "poll_drive": "CHECK_DRIVING_SECONDS",
    "poll_charge": "CHECK_CHARGING_SECONDS",
    "poll_awake": "CHECK_AWAKE_SECONDS",
    "poll_asleep": "CHECK_ASLEEP_SECONDS",
    "trip_stop_seconds": "TRIP_STOP_SECONDS",
    "sentry_minutes": "SENTRY_CHECK_MINUTES",
    "keep_detail_days": "KEEP_DETAIL_DAYS",
    "lucid_region": "LUCID_REGION",
    "lucid_vin": "LUCID_VIN",
    "map_tiles": "MAP_TILE_URL",
    "map_attribution": "MAP_ATTRIBUTION",
    "carto_key": "CARTO_KEY",
}
ALERT_ENV = {key: "ALERT_" + key.upper() for key, _, _ in ALERTS}
# secret -> environment variable that gives its starting value
SECRET_ENV = {
    "lucid_username": "LUCID_USERNAME",
    "lucid_password": "LUCID_PASSWORD",
    "ntfy_token": "NTFY_TOKEN",
    "web_username": "WEB_USERNAME",
    "web_password": "WEB_PASSWORD",
}
TRUE = {"1", "true", "yes", "on"}
FALSE = {"0", "false", "no", "off"}


class _Credit(HTMLParser):
    """Keeps plain text and http(s) links from a map credit line; drops every other tag."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.open_link = [], False

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href") or ""
        if tag == "a" and re.match(r"^https?://", href) and not self.open_link:
            self.out.append(f'<a href="{html.escape(href)}" target="_blank" rel="noopener">')
            self.open_link = True

    def handle_endtag(self, tag):
        if tag == "a" and self.open_link:
            self.out.append("</a>")
            self.open_link = False

    def handle_data(self, data):
        self.out.append(html.escape(data))


def safe_credit(text):
    parser = _Credit()
    parser.feed(text)
    parser.close()
    return "".join(parser.out) + ("</a>" if parser.open_link else "")


def _clean(key, value):
    """A setting value checked and converted, or None if it isn't valid."""
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        return True if text in TRUE else False if text in FALSE else None
    if key in LIMITS:
        try:
            number = float(str(value).strip().lstrip("$€£¥"))
        except (TypeError, ValueError):
            return None
        if number != number:        # NaN
            return None
        low, high = LIMITS[key]
        number = min(max(number, low), high)
        return int(round(number)) if isinstance(default, int) else number
    text = str(value if value is not None else "").strip()
    if key == "units":
        text = text.lower()
        return text if text in ("us", "metric") else None
    if key == "currency":
        return text[:4] or None
    if key == "timezone":
        return text if text in zone_names() else None
    if key == "ntfy_server":
        text = text.rstrip("/")
        return text if re.match(r"^https?://\S+$", text) else (DEFAULTS["ntfy_server"] if not text else None)
    if key == "ntfy_topic":
        return "".join(ch for ch in text if ch.isalnum() or ch in "-_")[:64]
    if key == "lucid_region":
        text = text.lower()
        return text if text in REGIONS else None
    if key == "lucid_vin":
        return "".join(ch for ch in text.upper() if ch.isalnum())[:17]
    if key == "map_tiles":
        if not text:
            return DEFAULT_TILES
        return text[:500] if re.match(r"^https?://\S+$", text) and "{z}" in text else None
    if key == "carto_key":
        return "".join(ch for ch in text if ch.isalnum() or ch in "-_.")[:200]
    if key == "map_attribution":
        return safe_credit(text[:500]) if text else DEFAULT_TILE_CREDIT
    if key == "app_url":
        text = text.rstrip("/")
        return text[:300] if (not text or re.match(r"^https?://\S+$", text)) else None
    return text[:300]


def from_environment(environ=None):
    """(values, names, alerts, alert_names) for every setting given a starting value in the environment."""
    env = os.environ if environ is None else environ
    values, names = {}, {}
    for key, name in ENV.items():
        raw = env.get(name)
        if raw is None or str(raw).strip() == "":
            continue
        value = _clean(key, raw)
        if value is None:
            print(f"[settings] ignoring {name}={raw!r}: not a valid value", flush=True)
            continue
        values[key], names[key] = value, name
    if "offpeak_rate" in values:            # a night price turns the night rate on
        values["tou"], names["tou"] = True, "NIGHT_PRICE"
    lat, lon = str(env.get("HOME_LATITUDE", "")).strip(), str(env.get("HOME_LONGITUDE", "")).strip()
    if lat and lon:
        try:
            values["home"] = {"lat": float(lat), "lon": float(lon)}
            names["home"] = "HOME_LATITUDE and HOME_LONGITUDE"
        except ValueError:
            print("[settings] ignoring HOME_LATITUDE/HOME_LONGITUDE: not numbers", flush=True)
    alerts, alert_names = {}, {}
    for key, name in ALERT_ENV.items():
        raw = str(env.get(name, "")).strip().lower()
        if raw in TRUE or raw in FALSE:
            alerts[key], alert_names[key] = raw in TRUE, name
        elif raw:
            print(f"[settings] ignoring {name}={raw!r}: use on or off", flush=True)
    return values, names, alerts, alert_names


# ---------------------------------------------------------------- secrets
class Secrets:
    """Passwords and tokens set on the page. A key that is present with "" means "turned off on the page"."""

    def __init__(self, path=None):
        self.path = path
        self.data = {}
        if path and os.path.exists(path):
            try:
                with open(path) as f:
                    self.data = json.load(f) or {}
            except (OSError, ValueError):
                print("[settings] couldn't read account.json; starting without saved passwords", flush=True)

    def get(self, key):
        return self.data.get(key)

    def has(self, key):
        return key in self.data

    def set(self, key, value):
        self.data[key] = value
        self._save()

    def delete(self, *keys):
        for key in keys:
            self.data.pop(key, None)
        self._save()

    def _save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f)
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass


def hash_password(password, salt=None, rounds=240_000):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), rounds).hex()
    return f"pbkdf2-sha256${rounds}${salt}${digest}"


def password_matches(password, stored):
    try:
        _, rounds, salt, digest = stored.split("$")
        return hmac.compare_digest(hash_password(password, salt, int(rounds)).split("$")[3], digest)
    except (ValueError, AttributeError):
        return False


# ---------------------------------------------------------------- settings
def _migrate(old):
    """Settings saved by version 1.0 (all values, defaults included) -> only the ones changed on the page."""
    edits = {}
    for key, value in (old or {}).items():
        if key == "alerts" and isinstance(value, dict):
            changed = {k: v for k, v in value.items() if k in DEFAULTS["alerts"] and v != DEFAULTS["alerts"][k]}
            if changed:
                edits["alerts"] = changed
        elif key == "ntfy_topic" and re.fullmatch(r"gravitas-[0-9a-f]{16}", str(value or "")):
            continue                        # the made-up topic, not a choice
        elif key in DEFAULTS and key != "ntfy_token" and value != DEFAULTS[key]:
            edits[key] = value
    return edits


class Settings:
    def __init__(self, db, environ=None, secrets_store=None):
        self.db = db
        self.env = os.environ if environ is None else environ
        self.secrets = secrets_store if secrets_store is not None else Secrets()
        self.env_values, self.from_env, self.env_alerts, self.alerts_from_env = from_environment(self.env)
        edits = db.get("settings_edits")
        if edits is None:
            old = db.get("settings")
            edits = _migrate(old)
            if old and old.get("ntfy_token") and not self.secrets.has("ntfy_token"):
                self.secrets.set("ntfy_token", old["ntfy_token"])
            if old and old.get("ntfy_topic") and "ntfy_topic" not in edits:
                db.put("generated", {"ntfy_topic": old["ntfy_topic"]})
            db.put("settings_edits", edits)
            if old is not None:
                db.run("DELETE FROM kv WHERE key='settings'")
        self.edits = edits
        self.generated = db.get("generated") or {}
        if not self.generated.get("ntfy_topic"):
            self.generated["ntfy_topic"] = "gravitas-" + secrets.token_hex(8)
            db.put("generated", self.generated)
        self.auth_version = 0
        if str(self.env.get("RESET_WEB_PASSWORD", "")).strip().lower() in TRUE and \
                (self.secrets.has("web_password_hash") or self.secrets.has("web_username")):
            self.secrets.delete("web_password_hash", "web_username")
            print("[settings] RESET_WEB_PASSWORD: the page password set on the page was removed. "
                  "Take RESET_WEB_PASSWORD out of .env now.", flush=True)
        self._compute()

    # ------------------------------------------------------------ values
    def _compute(self):
        values = {k: v for k, v in DEFAULTS.items() if k != "alerts"}
        values["ntfy_topic"] = self.generated.get("ntfy_topic", "")
        values.update(self.env_values)
        values.update({k: v for k, v in self.edits.items() if k != "alerts"})
        values["alerts"] = {**DEFAULTS["alerts"], **self.env_alerts, **(self.edits.get("alerts") or {})}
        values["ntfy_token"] = self.secret("ntfy_token")
        self.values = values
        _LOCAL[0] = _zone(values["timezone"])

    def __getitem__(self, key):
        return self.values[key]

    def get(self, key, default=None):
        return self.values.get(key, default)

    def save(self):
        self.db.put("settings_edits", self.edits)
        self._compute()

    def alert_on(self, key):
        return bool(self.values["alerts"].get(key, False))

    def starting_value(self, key):
        """What a setting goes back to with Reset: the .env value, or the built-in default."""
        if key in self.env_values:
            return self.env_values[key]
        if key == "ntfy_topic":
            return self.generated.get("ntfy_topic", "")
        return DEFAULTS.get(key)

    def update(self, changes):
        """Apply changes from the web page. Returns the names of settings that were not valid."""
        bad = []
        for key, value in (changes or {}).items():
            if key == "reset":
                for k in value if isinstance(value, list) else [value]:
                    if k == "ntfy_token":
                        self.secrets.delete("ntfy_token")
                    elif isinstance(k, str) and k.startswith("alerts."):
                        (self.edits.get("alerts") or {}).pop(k[7:], None)
                    else:
                        self.edits.pop(k, None)
            elif key == "alerts" and isinstance(value, dict):
                for k, v in value.items():
                    if k in DEFAULTS["alerts"]:
                        self.edits.setdefault("alerts", {})[k] = bool(v)
            elif key == "home":
                if value is None:
                    self.edits["home"] = None
                elif isinstance(value, dict):
                    try:
                        lat, lon = float(value["lat"]), float(value["lon"])
                        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                            raise ValueError
                    except (KeyError, TypeError, ValueError):
                        bad.append(key)
                        continue
                    self.edits["home"] = {"lat": lat, "lon": lon}
            elif key == "ntfy_token":
                self.secrets.set("ntfy_token", str(value or "").strip()[:500])
            elif key in DEFAULTS and key != "alerts":
                cleaned = _clean(key, value)
                if cleaned is None:
                    bad.append(key)
                else:
                    self.edits[key] = cleaned
        self.save()
        return bad

    # ------------------------------------------------------------ secrets
    def secret(self, key):
        """A password or token: the one set on the page, else the starting value from .env, else ""."""
        if self.secrets.has(key):
            return self.secrets.get(key) or ""
        raw = str(self.env.get(SECRET_ENV[key], "") or "")
        return raw if key.endswith("password") else raw.strip()

    def set_lucid_account(self, username, password):
        self.secrets.set("lucid_username", username)
        self.secrets.set("lucid_password", password)

    def web_username(self):
        if self.secrets.has("web_username"):
            return self.secrets.get("web_username") or "gravitas"
        return str(self.env.get("WEB_USERNAME", "")).strip() or "gravitas"

    def web_password_on(self):
        if self.secrets.has("web_password_hash"):
            return bool(self.secrets.get("web_password_hash"))
        return bool(self.env.get("WEB_PASSWORD", ""))

    def check_web_password(self, given):
        if self.secrets.has("web_password_hash"):
            stored = self.secrets.get("web_password_hash")
            return bool(stored) and password_matches(given, stored)
        expected = str(self.env.get("WEB_PASSWORD", "") or "")
        return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())

    def set_web_password(self, username, password):
        """password "" turns the page password off (even if WEB_PASSWORD is in .env)."""
        self.secrets.set("web_username", (username or "").strip()[:60] or "gravitas")
        self.secrets.set("web_password_hash", hash_password(password) if password else "")
        self.auth_version += 1

    # ------------------------------------------------------------ for the page
    def public(self):
        out = {k: v for k, v in self.values.items() if k != "ntfy_token"}
        out["ntfy_token_set"] = bool(self.values["ntfy_token"])
        out["ntfy_token_from_env"] = not self.secrets.has("ntfy_token") and bool(self.values["ntfy_token"])
        out["from_env"] = dict(self.from_env)
        out["edited"] = sorted(k for k in self.edits if k != "alerts")
        out["regions"] = REGIONS
        hour = self.values["plugin_hour"]
        fmt = dict(self.values, plugin_hour_text=f"{hour - 12 if hour > 12 else hour} {'PM' if hour >= 12 else 'AM'}")
        edited_alerts = self.edits.get("alerts") or {}
        out["alert_list"] = [{"key": k, "label": label.format(**fmt), "template": label, "on": self.alert_on(k),
                              "from_env": self.alerts_from_env.get(k), "edited": k in edited_alerts}
                             for k, label, _ in ALERTS]
        return out

    def account(self):
        """What the page may know about the sign-ins: never the passwords themselves."""
        return {
            "lucid_username": self.secret("lucid_username"),
            "lucid_password_saved": bool(self.secret("lucid_password")),
            "lucid_from_env": not self.secrets.has("lucid_username") and bool(self.secret("lucid_username")),
            "web_username": self.web_username(),
            "web_password_on": self.web_password_on(),
            "web_password_from_env": not self.secrets.has("web_password_hash") and self.web_password_on(),
        }

    def rate_at(self, ts):
        """Home electricity price per kWh at a moment, using the night price when it's on."""
        if not self.values["tou"]:
            return self.values["home_rate"]
        hour = datetime.fromtimestamp(ts, local_zone()).hour
        start, end = self.values["offpeak_start"], self.values["offpeak_end"]
        night = (start <= hour < end) if start < end else (hour >= start or hour < end)
        return self.values["offpeak_rate"] if night else self.values["home_rate"]

    def map_style(self):
        """(tiles, credit, darken): the map the page draws. OpenStreetMap's tiles are light, so the page darkens them."""
        tiles, credit = self.values["map_tiles"], self.values["map_attribution"]
        if tiles == DEFAULT_TILES and self.values["carto_key"]:
            return CARTO_TILES + self.values["carto_key"], CARTO_CREDIT, False
        return tiles, credit, "tile.openstreetmap.org" in tiles

    def money(self, amount):
        return f"{self.values['currency']}{amount:,.2f}"
