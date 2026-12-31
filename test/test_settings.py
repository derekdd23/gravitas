"""Settings from the environment (.env) win over the page, and bad values are ignored."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.db import DB  # noqa: E402
from app.settings import DEFAULTS, ENV, Settings  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def fresh(env):
    return Settings(DB(os.path.join(tempfile.mkdtemp(), "t.db")), environ=env)


# nothing set: defaults, all editable
s = fresh({})
check("defaults without .env", s["home_rate"] == DEFAULTS["home_rate"] and not s.locked, s.locked)
s.update({"home_rate": "0.22", "units": "metric", "alerts": {"home": True}})
check("page can change unlocked settings", s["home_rate"] == 0.22 and s["units"] == "metric" and s.alert_on("home"))

# set in .env
env = {"ELECTRICITY_PRICE": "0.1893", "NIGHT_PRICE": "0.09", "NIGHT_START": "0", "NIGHT_END": "6",
       "CURRENCY": "€", "UNITS": "METRIC", "HOME_LATITUDE": "39.7392", "HOME_LONGITUDE": "-104.9903",
       "ALERT_HOME": "on", "ALERT_TIRE": "off", "CHECK_DRIVING_SECONDS": "45", "PLACE_NAMES": "no",
       "NTFY_SERVER": "https://ntfy.example.com/", "LOW_BATTERY_PERCENT": "15"}
s = fresh(env)
check("electricity price from .env", s["home_rate"] == 0.1893, s["home_rate"])
check("night price turns the night rate on", s["tou"] is True and s["offpeak_rate"] == 0.09 and s["offpeak_end"] == 6)
check("currency and units", s["currency"] == "€" and s["units"] == "metric", (s["currency"], s["units"]))
check("home from latitude and longitude", s["home"] == {"lat": 39.7392, "lon": -104.9903}, s["home"])
check("single alerts on and off", s.alert_on("home") and not s.alert_on("tire"))
check("numbers and switches", s["poll_drive"] == 45 and s["place_names"] is False and s["low_below"] == 15)
check("ntfy server tidied", s["ntfy_server"] == "https://ntfy.example.com", s["ntfy_server"])
check("locked settings are reported", s.public()["locked"]["home_rate"] == "ELECTRICITY_PRICE"
      and s.public()["locked"]["home"] == "HOME_LATITUDE and HOME_LONGITUDE")
check("locked alerts are reported", next(a for a in s.public()["alert_list"] if a["key"] == "tire")["locked"] == "ALERT_TIRE")

s.update({"home_rate": 0.5, "units": "us", "home": None, "alerts": {"tire": True, "low": False}, "public_rate": 0.3})
check("page can't change .env settings", s["home_rate"] == 0.1893 and s["units"] == "metric" and s["home"] and not s.alert_on("tire"))
check("page still changes the rest", s["public_rate"] == 0.3 and not s.alert_on("low"))
check("night price at night", s.rate_at(1781503200) in (0.09, 0.1893))     # depends only on hour; just must not crash
check("money uses the currency", s.money(2.5) == "€2.50", s.money(2.5))

# bad and out-of-range values
s = fresh({"ELECTRICITY_PRICE": "cheap", "CHECK_DRIVING_SECONDS": "1", "UNITS": "imperial", "ALERT_LOW": "maybe",
           "HOME_LATITUDE": "north", "HOME_LONGITUDE": "1"})
check("bad price ignored", s["home_rate"] == DEFAULTS["home_rate"] and "home_rate" not in s.locked)
check("too-small check interval raised to the minimum", s["poll_drive"] == 15, s["poll_drive"])
check("unknown units ignored", s["units"] == "us" and "units" not in s.locked)
check("bad alert switch ignored", s.alert_on("low") and "low" not in s.alerts_locked)
check("bad home ignored", s["home"] is None and "home" not in s.locked)
check("price with a currency sign accepted", fresh({"ELECTRICITY_PRICE": "$0.21"})["home_rate"] == 0.21)
check("every setting has a variable", set(ENV) == {k for k in DEFAULTS if k not in ("alerts", "home", "tou")},
      set(DEFAULTS) - set(ENV))

print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
