"""Settings.

Every setting can come from an environment variable (your .env file). A value set there
wins and shows greyed out on the Settings page; anything not set there can be changed
on the page and is kept in the database.
"""

import os
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo(os.environ.get("TZ") or "UTC")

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
    ("fault", "The car reports a battery or powertrain fault", True),
    ("home", "Car arrives at or leaves home", False),
    ("app", "This app can't reach Lucid", True),
]

DEFAULTS = {
    "units": "us",
    "currency": "$",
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
    "ntfy_token": "",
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
}

LIMITS = {
    "home_rate": (0, 50), "offpeak_rate": (0, 50), "public_rate": (0, 50),
    "offpeak_start": (0, 23), "offpeak_end": (0, 23), "home_radius_m": (30, 2000),
    "low_below": (1, 90), "plugin_below": (1, 100), "plugin_hour": (12, 23),
    "unlocked_minutes": (1, 240), "open_minutes": (1, 240), "tire_below_psi": (15, 60),
    "poll_drive": (15, 300), "poll_charge": (30, 600), "poll_awake": (30, 600), "poll_asleep": (60, 1800),
    "trip_stop_seconds": (60, 1800), "sentry_minutes": (0, 1440), "keep_detail_days": (30, 36500),
}

# setting -> environment variable
ENV = {
    "units": "UNITS",
    "currency": "CURRENCY",
    "home_rate": "ELECTRICITY_PRICE",
    "offpeak_rate": "NIGHT_PRICE",
    "offpeak_start": "NIGHT_START",
    "offpeak_end": "NIGHT_END",
    "public_rate": "PUBLIC_CHARGING_PRICE",
    "home_radius_m": "HOME_RADIUS_METERS",
    "place_names": "PLACE_NAMES",
    "ntfy_server": "NTFY_SERVER",
    "ntfy_topic": "NTFY_TOPIC",
    "ntfy_token": "NTFY_TOKEN",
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
}
ALERT_ENV = {key: "ALERT_" + key.upper() for key, _, _ in ALERTS}
TRUE = {"1", "true", "yes", "on"}
FALSE = {"0", "false", "no", "off"}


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
        low, high = LIMITS[key]
        number = min(max(number, low), high)
        return int(round(number)) if isinstance(default, int) else number
    text = str(value if value is not None else "").strip()
    if key == "units":
        text = text.lower()
        return text if text in ("us", "metric") else None
    if key == "currency":
        return text[:4] or None
    if key == "ntfy_server":
        return text.rstrip("/") or DEFAULTS["ntfy_server"]
    if key == "ntfy_topic":
        return "".join(ch for ch in text if ch.isalnum() or ch in "-_")[:64]
    return text[:300]


def from_environment(environ=None):
    """(values, locked) for every setting set in the environment. locked maps setting -> variable name."""
    env = os.environ if environ is None else environ
    values, locked = {}, {}
    for key, name in ENV.items():
        raw = env.get(name)
        if raw is None or str(raw).strip() == "":
            continue
        value = _clean(key, raw)
        if value is None:
            print(f"[settings] ignoring {name}={raw!r}: not a valid value", flush=True)
            continue
        values[key], locked[key] = value, name
    if "offpeak_rate" in values:            # a night price turns the night rate on
        values["tou"], locked["tou"] = True, "NIGHT_PRICE"
    lat, lon = env.get("HOME_LATITUDE", "").strip(), env.get("HOME_LONGITUDE", "").strip()
    if lat and lon:
        try:
            values["home"] = {"lat": float(lat), "lon": float(lon)}
            locked["home"] = "HOME_LATITUDE and HOME_LONGITUDE"
        except ValueError:
            print("[settings] ignoring HOME_LATITUDE/HOME_LONGITUDE: not numbers", flush=True)
    alerts, alerts_locked = {}, {}
    for key, name in ALERT_ENV.items():
        raw = str(env.get(name, "")).strip().lower()
        if raw in TRUE or raw in FALSE:
            alerts[key], alerts_locked[key] = raw in TRUE, name
        elif raw:
            print(f"[settings] ignoring {name}={raw!r}: use on or off", flush=True)
    return values, locked, alerts, alerts_locked


class Settings:
    def __init__(self, db, environ=None):
        self.db = db
        stored = db.get("settings", {}) or {}
        self.env_values, self.locked, env_alerts, self.alerts_locked = from_environment(environ)
        self.stored = {**{k: v for k, v in DEFAULTS.items() if k != "alerts"}, **stored}
        self.stored["alerts"] = {**DEFAULTS["alerts"], **(stored.get("alerts") or {})}
        if not self.stored.get("ntfy_topic"):
            self.stored["ntfy_topic"] = "gravitas-" + secrets.token_hex(8)
            self.save()
        self.values = {**self.stored, **self.env_values}
        self.values["alerts"] = {**self.stored["alerts"], **env_alerts}

    def __getitem__(self, key):
        return self.values[key]

    def get(self, key, default=None):
        return self.values.get(key, default)

    def save(self):
        self.db.put("settings", self.stored)

    def alert_on(self, key):
        return bool(self.values["alerts"].get(key, False))

    def update(self, changes):
        """Apply changes from the web page. Settings that come from .env are left alone."""
        for key, value in (changes or {}).items():
            if key in self.locked:
                continue
            if key == "alerts" and isinstance(value, dict):
                for k, v in value.items():
                    if k in self.stored["alerts"] and k not in self.alerts_locked:
                        self.stored["alerts"][k] = self.values["alerts"][k] = bool(v)
            elif key == "home":
                if value is None:
                    self.stored["home"] = self.values["home"] = None
                elif isinstance(value, dict):
                    try:
                        home = {"lat": float(value["lat"]), "lon": float(value["lon"])}
                    except (KeyError, TypeError, ValueError):
                        continue
                    self.stored["home"] = self.values["home"] = home
            elif key in DEFAULTS and key != "alerts":
                cleaned = _clean(key, value)
                if cleaned is not None:
                    self.stored[key] = self.values[key] = cleaned
        self.save()

    def public(self):
        out = {k: v for k, v in self.values.items()}
        out["ntfy_token"] = "set" if self.values["ntfy_token"] else ""
        out["locked"] = dict(self.locked)
        hour = self.values["plugin_hour"]
        fmt = dict(self.values, plugin_hour_text=f"{hour - 12 if hour > 12 else hour} {'PM' if hour >= 12 else 'AM'}")
        out["alert_list"] = [{"key": k, "label": label.format(**fmt), "on": self.alert_on(k),
                              "locked": self.alerts_locked.get(k)} for k, label, _ in ALERTS]
        return out

    def rate_at(self, ts):
        """Home electricity price per kWh at a moment, using the night price when it's on."""
        if not self.values["tou"]:
            return self.values["home_rate"]
        hour = datetime.fromtimestamp(ts, LOCAL).hour
        start, end = self.values["offpeak_start"], self.values["offpeak_end"]
        night = (start <= hour < end) if start < end else (hour >= start or hour < end)
        return self.values["offpeak_rate"] if night else self.values["home_rate"]

    def money(self, amount):
        return f"{self.values['currency']}{amount:,.2f}"
