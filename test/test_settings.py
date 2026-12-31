"""Settings: .env gives starting values, the page wins, Reset goes back; passwords are kept apart and hashed."""

import json
import os
import stat
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.db import DB  # noqa: E402
from app.settings import DEFAULTS, ENV, Secrets, Settings, local_zone, safe_credit  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def fresh(env, folder=None):
    folder = folder or tempfile.mkdtemp()
    return Settings(DB(os.path.join(folder, "t.db")), environ=env,
                    secrets_store=Secrets(os.path.join(folder, "account.json"))), folder


# nothing set: defaults, all editable
s, _ = fresh({})
check("defaults without .env", s["home_rate"] == DEFAULTS["home_rate"] and not s.from_env, s.from_env)
check("a private ntfy topic is made up", s["ntfy_topic"].startswith("gravitas-"), s["ntfy_topic"])
s.update({"home_rate": "0.22", "units": "metric", "alerts": {"home": True}})
check("page changes settings", s["home_rate"] == 0.22 and s["units"] == "metric" and s.alert_on("home"))
check("page changes are reported", {"home_rate", "units"} <= set(s.public()["edited"]))

# .env gives starting values
env = {"ELECTRICITY_PRICE": "0.2109", "NIGHT_PRICE": "0.09", "NIGHT_START": "0", "NIGHT_END": "6",
       "CURRENCY": "€", "UNITS": "METRIC", "HOME_LATITUDE": "39.7392", "HOME_LONGITUDE": "-104.9903",
       "ALERT_HOME": "on", "ALERT_TIRE": "off", "CHECK_DRIVING_SECONDS": "45", "PLACE_NAMES": "no",
       "NTFY_SERVER": "https://ntfy.example.com/", "NTFY_TOPIC": "car", "LOW_BATTERY_PERCENT": "15",
       "TZ": "America/Denver", "LUCID_REGION": "EU", "MAP_TILE_URL": "https://tiles.example.com/{z}/{x}/{y}.png"}
s, folder = fresh(env)
check("electricity price from .env", s["home_rate"] == 0.2109, s["home_rate"])
check("night price turns the night rate on", s["tou"] is True and s["offpeak_rate"] == 0.09 and s["offpeak_end"] == 6)
check("currency and units", s["currency"] == "€" and s["units"] == "metric", (s["currency"], s["units"]))
check("home from latitude and longitude", s["home"] == {"lat": 39.7392, "lon": -104.9903}, s["home"])
check("single alerts on and off", s.alert_on("home") and not s.alert_on("tire"))
check("numbers and switches", s["poll_drive"] == 45 and s["place_names"] is False and s["low_below"] == 15)
check("ntfy server tidied, topic from .env", s["ntfy_server"] == "https://ntfy.example.com" and s["ntfy_topic"] == "car")
check("time zone, region, map", s["timezone"] == "America/Denver" and str(local_zone()) == "America/Denver"
      and s["lucid_region"] == "eu" and "tiles.example.com" in s["map_tiles"])
check(".env names are reported", s.public()["from_env"]["home_rate"] == "ELECTRICITY_PRICE")

# the page wins over .env, and Reset goes back
bad = s.update({"home_rate": 0.1289, "units": "us", "home": None, "alerts": {"tire": True}, "timezone": "America/New_York",
                "low_below": "25", "plugin_below": 40, "plugin_hour": "20"})
check("page wins over .env", s["home_rate"] == 0.1289 and s["units"] == "us" and s["home"] is None and s.alert_on("tire"))
check("alert numbers change", (s["low_below"], s["plugin_below"], s["plugin_hour"]) == (25, 40, 20),
      (s["low_below"], s["plugin_below"], s["plugin_hour"]))
check("alert text follows the numbers", next(a for a in s.public()["alert_list"] if a["key"] == "plugin")["label"]
      == "Not plugged in at home by 8 PM with less than 40%")
check("time zone changes right away", str(local_zone()) == "America/New_York" and not bad, (local_zone(), bad))
s2, _ = fresh(env, folder)
check("page changes survive a restart", s2["home_rate"] == 0.1289 and s2["home"] is None and s2.alert_on("tire"))
s2.update({"reset": ["home_rate", "home", "alerts.tire", "timezone"]})
check("reset goes back to the .env value", s2["home_rate"] == 0.2109 and s2["home"]["lat"] == 39.7392
      and not s2.alert_on("tire") and s2["timezone"] == "America/Denver")
s2.update({"reset": ["units"]})
s3, _ = fresh({})
s3.update({"units": "metric"})
s3.update({"reset": ["units"]})
check("reset without .env goes back to the default", s3["units"] == "us")

# bad values are refused, not saved
s, _ = fresh({"ELECTRICITY_PRICE": "cheap", "CHECK_DRIVING_SECONDS": "1", "UNITS": "imperial", "ALERT_LOW": "maybe",
              "HOME_LATITUDE": "north", "HOME_LONGITUDE": "1", "TZ": "Mars/Base"})
check("bad price ignored", s["home_rate"] == DEFAULTS["home_rate"] and "home_rate" not in s.from_env)
check("too-small check interval raised to the minimum", s["poll_drive"] == 15, s["poll_drive"])
check("unknown units and time zone ignored", s["units"] == "us" and s["timezone"] == "UTC")
check("bad alert switch ignored", s.alert_on("low") and "low" not in s.alerts_from_env)
check("bad home ignored", s["home"] is None and "home" not in s.from_env)
bad = s.update({"timezone": "Nowhere/Land", "units": "furlongs", "map_tiles": "javascript:alert(1)",
                "ntfy_server": "ftp://x", "home": {"lat": 200, "lon": 0}, "home_rate": "abc"})
check("bad page values refused", set(bad) == {"timezone", "units", "map_tiles", "ntfy_server", "home", "home_rate"}, bad)
check("price with a currency sign accepted", fresh({"ELECTRICITY_PRICE": "$0.21"})[0]["home_rate"] == 0.21)
credit = safe_credit('<b>Hi</b> <a href="https://x.org" onclick="evil()">OSM</a><script>bad()</script><a href="javascript:x">y</a>')
check("map credit keeps only text and web links", "onclick" not in credit and "<script" not in credit and "javascript" not in credit
      and '<a href="https://x.org"' in credit and "OSM</a>" in credit, credit)
check("every setting has a variable",
      set(ENV) == {k for k in DEFAULTS if k not in ("alerts", "home", "tou")}, set(DEFAULTS) ^ set(ENV))

# passwords and tokens
s, folder = fresh({"LUCID_USERNAME": "env@example.com", "LUCID_PASSWORD": "envpw", "NTFY_TOKEN": "tk_env",
                   "WEB_PASSWORD": "envpage"})
check("sign-in from .env as the starting value", s.secret("lucid_username") == "env@example.com" and s.account()["lucid_from_env"])
check("ntfy token from .env", s["ntfy_token"] == "tk_env" and s.public()["ntfy_token_set"])
pub = json.dumps(s.public()) + json.dumps(s.account())
check("passwords and tokens never go to the page", "envpw" not in pub and "tk_env" not in pub and "envpage" not in pub)
check("page password from .env works", s.web_password_on() and s.check_web_password("envpage") and not s.check_web_password("x"))
s.set_lucid_account("page@example.com", "pagepw")
s.update({"ntfy_token": "tk_page"})
s.set_web_password("alex", "a long password")
check("page sign-in wins over .env", s.secret("lucid_username") == "page@example.com" and s.secret("lucid_password") == "pagepw")
check("page password replaces the .env one", s.check_web_password("a long password") and not s.check_web_password("envpage")
      and s.web_username() == "alex")
path = os.path.join(folder, "account.json")
saved = open(path).read()
check("page password is stored hashed", "a long password" not in saved and "pbkdf2-sha256$" in saved)
check("account.json is private to the app", stat.S_IMODE(os.stat(path).st_mode) == 0o600, oct(os.stat(path).st_mode))
check("passwords aren't in the database", "pagepw" not in json.dumps(s.db.q("SELECT * FROM kv")))
s.set_web_password("alex", "")
check("page password can be turned off even with WEB_PASSWORD in .env", not s.web_password_on())
s.update({"reset": ["ntfy_token"]})
check("reset token goes back to .env", s["ntfy_token"] == "tk_env")
s.update({"ntfy_token": ""})
check("token can be removed", s["ntfy_token"] == "" and not s.public()["ntfy_token_set"])
s.set_web_password("alex", "another password")
s4, _ = fresh({"RESET_WEB_PASSWORD": "yes", "WEB_PASSWORD": "envpage"}, folder)
check("RESET_WEB_PASSWORD clears the page-set password", s4.check_web_password("envpage")
      and not s4.check_web_password("another password") and s4.secret("lucid_password") == "pagepw")

# settings saved by version 1.0 (every value, defaults included) move over
folder = tempfile.mkdtemp()
db = DB(os.path.join(folder, "t.db"))
old = {k: v for k, v in DEFAULTS.items()}
old.update({"ntfy_topic": "gravitas-0123456789abcdef", "ntfy_token": "tk_old", "public_rate": 0.4,
            "alerts": {**DEFAULTS["alerts"], "home": True}})
db.put("settings", old)
s = Settings(db, environ={"ELECTRICITY_PRICE": "0.2109"}, secrets_store=Secrets(os.path.join(folder, "account.json")))
check("1.0 settings: only real changes kept", s.edits == {"public_rate": 0.4, "alerts": {"home": True}}, s.edits)
check("1.0 settings: .env price now applies", s["home_rate"] == 0.2109)
check("1.0 settings: made-up topic kept, token moved", s["ntfy_topic"] == "gravitas-0123456789abcdef" and s["ntfy_token"] == "tk_old"
      and db.get("settings") is None)

print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
