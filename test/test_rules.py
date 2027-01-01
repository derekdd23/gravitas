"""Scenario tests for trips, charging and alert rules, using made-up snapshots."""

import asyncio
import copy
import os
import sys
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["TZ"] = "America/Denver"

from app.db import DB  # noqa: E402
from app.settings import Settings  # noqa: E402
from app.tracker import Tracker  # noqa: E402

NY = ZoneInfo("America/Denver")
HOME = (39.7392, -104.9903)
AWAY = (39.8392, -104.8903)

BASE = {
    "ts": 0, "car_ts": 0, "connected": True, "model": "gravity", "variant": "touring", "nickname": "",
    "power": "sleep", "gear": "park", "drive_mode": "comfort", "speed": 0.0, "odo": 100.0,
    "soc": 60.0, "kwh": 50.0, "cap_kwh": 84.6, "range_km": 300.0, "real_range_km": 270.0,
    "rated_whmi": 252.9, "learned_whmi": 285.0, "batt_kw": 0.0, "health": 100.0, "cell_min": 15, "cell_max": 16,
    "precon": "off", "low_charge": False, "inside_c": 15, "outside_c": 10,
    "lat": HOME[0], "lon": HOME[1], "elev_m": 300.0, "heading": 0, "gps_acc_m": 5,
    "charge_state": "not_connected", "energy_type": None, "charge_kw": None, "port_kw": None,
    "session_kwh": None, "session_mi": None, "minutes_left": None, "limit": 80.0, "amps": 32,
    "wh_to_limit": None, "scheduled": "idle", "port_door": "closed",
    "locked": True, "lock_state": "locked", "doors": {}, "windows": {}, "open": [],
    "alarm": "armed", "alarm_mode": "on", "sentry": "idle", "sentry_threat": "idle", "sentry_usb": "connected",
    "occupant": "no_request", "living": "disabled", "ride_height": "standard", "keyfob_low": False,
    "tires": {"fl": 2.9, "fr": 2.9, "rl": 2.9, "rr": 2.9}, "tire_warn": [], "tire_sensor": [],
    "sw": "3.7.3", "sw_available": "", "sw_update": False, "sw_state": "success", "sw_percent": None,
    "hvac": "off", "cabin_set_c": 20, "seats": {}, "fault": "normal", "low_power": False, "lte": "connected",
    "wifi": "connected", "critical_charge": False, "battery_warning": False, "range_cold_km": 0.0,
    "sentry_active": False, "sentry_paused": ["at home"], "keep_climate": "inactive", "keep_climate_mode": "idle",
    "climate_limited": False, "powertrain_message": "blank_no_message", "powertrain_notice": "none",
    "charge_status": "default", "lights_on": [],
}

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


class Rig:
    def __init__(self, path=None):
        self.path = path or tempfile.mktemp(suffix=".db")
        self.db = DB(self.path)
        self.settings = Settings(self.db)
        self.settings.update({"home": {"lat": HOME[0], "lon": HOME[1]}, "alerts": {"home": True}})
        self.sent = []
        self.tracker = Tracker(self.db, self.settings, self.alert)
        self.t = datetime(2026, 12, 30, 12, 0, tzinfo=NY).timestamp()
        self.s = copy.deepcopy(BASE)

    async def alert(self, key, title, body, level="default", attach=None):
        self.sent.append((key, title, body))

    def step(self, seconds=60, **changes):
        self.t += seconds
        self.s.update(changes)
        self.s["ts"] = self.s["car_ts"] = self.t
        asyncio.run(self.tracker.process(copy.deepcopy(self.s)))
        return self

    def keys(self):
        return [k for k, _, _ in self.sent]


def scenarios():
    # 1. unlocked while parked
    r = Rig()
    r.step(power="accessory", locked=False, lock_state="unlocked")
    for _ in range(9):
        r.step()
    check("unlocked: nothing before 10 min", "unlocked" not in r.keys(), r.keys())
    r.step(); r.step(); r.step()
    check("unlocked: one alert after 10 min", r.keys().count("unlocked") == 1, r.keys())
    r.step(locked=True, lock_state="locked"); r.step(locked=False, lock_state="unlocked")
    for _ in range(11):
        r.step()
    check("unlocked: fires again after re-locking", r.keys().count("unlocked") == 2, r.keys())

    # 2. liftgate open
    r = Rig()
    for _ in range(11):
        r.step(open=["liftgate"])
    check("open: liftgate alert", r.keys().count("open") == 1 and "Liftgate is open" in r.sent[-1][1], r.sent)

    # 3. low battery with hysteresis
    r = Rig()
    r.step(soc=19.0)
    check("low: fires at 19%", r.keys().count("low") == 1, r.keys())
    r.step(soc=21.0); r.step(soc=19.5)
    check("low: no repeat inside the 3% band", r.keys().count("low") == 1, r.keys())
    r.step(soc=25.0); r.step(soc=18.0)
    check("low: fires again after recovering", r.keys().count("low") == 2, r.keys())

    # 4. plug-in reminder
    r = Rig()
    r.t = datetime(2026, 12, 30, 21, 1, tzinfo=NY).timestamp()
    r.step(soc=40.0); r.step(soc=40.0)
    check("plugin: one reminder at 9 PM", r.keys().count("plugin") == 1, r.keys())
    r.step(charge_state="cable_connected"); r.step(charge_state="not_connected")
    check("plugin: only once per day", r.keys().count("plugin") == 1, r.keys())

    # 5. tire low for 5 minutes
    r = Rig()
    for _ in range(6):
        r.step(tires={"fl": 2.3, "fr": 2.9, "rl": 2.9, "rr": 2.9})
    check("tire: alert after 5 min", r.keys().count("tire") == 1, r.keys())

    # 6. alarm
    r = Rig()
    r.step(alarm="intrusion")
    check("alarm: immediate", r.keys() == ["alarm"], r.keys())

    # 7. software
    r = Rig()
    r.step(sw_update=True, sw_available="3.8.0"); r.step(); r.step()
    check("update ready: once", r.keys().count("update") == 1, r.keys())
    r.step(sw="3.8.0", sw_update=False, sw_available="")
    check("update installed: once", r.keys().count("update") == 2 and "installed" in r.sent[-1][1], r.sent)

    # 8. public DC charge away from home, to the limit
    r = Rig()
    r.step(lat=AWAY[0], lon=AWAY[1], odo=150.0)
    r.step(charge_state="charging", energy_type="dc", charge_kw=150.0, session_kwh=0.0, soc=30.0, kwh=25.0)
    for i in range(1, 20):
        r.step(charge_kw=150.0 - i * 3, session_kwh=i * 2.5, soc=30 + i * 2.6, kwh=25 + i * 2.3)
    r.step(charge_state="cable_connected", charge_kw=None, session_kwh=50.0, soc=80.0, kwh=67.5)
    c = r.db.one("SELECT * FROM charges")
    check("dc: one session, public, 50 kWh", c and c["at_home"] == 0 and abs(c["added_kwh"] - 50) < 0.01, c)
    check("dc: public price used", c and abs(c["cost"] - 50 * 0.48) < 0.01, c and c["cost"])
    check("dc: reached the limit, alert sent", c and c["end_reason"] == "limit" and "charge_done" in r.keys(), r.keys())
    check("dc: fastest 150 kW", c and c["max_kw"] == 150.0, c and c["max_kw"])

    # 9. unplugged mid-charge: no alert
    r = Rig()
    r.step(charge_state="charging", session_kwh=0.0, charge_kw=7.5)
    for i in range(1, 10):
        r.step(session_kwh=i * 0.12)
    r.step(charge_state="not_connected", session_kwh=1.1)
    c = r.db.one("SELECT * FROM charges")
    check("unplug: reason unplugged, no alert", c["end_reason"] == "unplugged" and not r.keys(), (c["end_reason"], r.keys()))
    check("unplug: home price", abs(c["cost"] - c["added_kwh"] * r.settings["home_rate"]) < 0.01, c)

    # 10. pause and resume on the same plug-in -> one session
    r = Rig()
    r.step(charge_state="charging", session_kwh=0.0, soc=60)
    r.step(session_kwh=2.0, soc=62)
    r.step(charge_state="cable_connected", session_kwh=2.0, soc=62)
    r.step(seconds=600, charge_state="charging", session_kwh=0.1, soc=62)
    r.step(session_kwh=3.0, soc=66)
    r.step(charge_state="cable_connected", session_kwh=3.0, soc=80)
    rows = r.db.q("SELECT * FROM charges")
    check("resume: merged into one session", len(rows) == 1 and abs(rows[0]["added_kwh"] - 5.0) < 0.01, rows)
    check("resume: first stop counted as early stop", r.keys()[:1] == ["charge_problem"], r.keys())

    # 10b. a new session the next day starts from the stale total, then resets
    r = Rig()
    r.step(charge_state="cable_connected", session_kwh=12.2)
    r.step(charge_state="not_connected", session_kwh=12.2)
    r.step(power="drive", gear="drive", speed=30, odo=101); r.step(power="sleep", gear="park", speed=0, odo=102)
    r.step(charge_state="charging", session_kwh=0.4)
    r.step(session_kwh=1.4)
    r.step(charge_state="cable_connected", session_kwh=1.4, soc=80)
    rows = r.db.q("SELECT * FROM charges")
    check("new session after a reset counts from zero", len(rows) == 1 and abs(rows[0]["added_kwh"] - 1.4) < 0.01, rows)

    # 11. driveway shuffle -> no trip
    r = Rig()
    r.step(power="drive", gear="reverse", speed=2.0)
    r.step(power="accessory", gear="park", speed=0.0)
    r.step(seconds=200)
    check("shuffle: no trip kept", r.db.one("SELECT COUNT(*) n FROM trips")["n"] == 0)
    check("shuffle: no left/arrived alerts kept beyond 'left home'", r.keys() in ([], ["home"]), r.keys())

    # 12. restart in the middle of a trip
    r = Rig()
    r.step()
    r.step(power="drive", gear="drive", speed=50.0, odo=100.5, kwh=49.9)
    r.step(odo=101.5, kwh=49.7, lat=39.7492, lon=-104.9803)
    r2 = Rig(r.path)
    r2.t, r2.s = r.t, r.s
    r2.step(odo=103.0, kwh=49.4, lat=AWAY[0], lon=AWAY[1])
    r2.step(power="accessory", gear="park", speed=0.0)
    r2.step(seconds=200)
    t = r2.db.one("SELECT * FROM trips")
    check("restart: trip carried on", t and abs((t["end_odo"] - t["start_odo"]) - 3.0) < 0.01, t)
    check("restart: energy used 0.6 kWh", t and abs((t["start_kwh"] - t["end_kwh"]) - 0.6) < 0.01, t)

    # 13. home arrival
    r = Rig()
    r.step(lat=AWAY[0], lon=AWAY[1])
    r.step(power="drive", gear="drive", speed=40, odo=101)
    r.step(odo=104, lat=HOME[0], lon=HOME[1])
    r.step(power="sleep", gear="park", speed=0)
    check("home: arrived alert", "home" in r.keys() and "Arrived home" in r.sent[-1][1], r.sent)

    # 14. pet mode switches off
    r = Rig()
    r.step(keep_climate="pet_mode_on", keep_climate_mode="on_occupied", hvac="on")
    check("pet mode on: no alert", not r.sent, r.sent)
    r.step(keep_climate="inactive", keep_climate_mode="off", hvac="off", inside_c=28)
    check("pet mode off: urgent alert with the inside temperature", r.sent and r.sent[-1][0] == "keep_climate"
          and "Pet mode switched off" in r.sent[-1][1] and "82°F" in r.sent[-1][2], r.sent)
    r.step()
    check("pet mode off: alerted once", len(r.sent) == 1, r.sent)

    # 15. Keep Climate limited
    r = Rig()
    r.step(keep_climate="enabled", hvac="on")
    r.step(climate_limited=True, soc=12.0)
    check("Keep Climate limited: alert", r.sent and r.sent[-1][1] == "Keep Climate is limited", r.sent)
    r.step(climate_limited=True)
    check("Keep Climate limited: once", len([x for x in r.sent if x[0] == "keep_climate"]) == 1, r.sent)

    # 16. Sentry can't record
    r = Rig()
    r.step(sentry="enabled", sentry_paused=["USB drive full"])
    check("Sentry USB full: waits 10 minutes", not r.sent, r.sent)
    r.step(seconds=600)
    check("Sentry USB full: alert", r.sent and r.sent[-1][0] == "sentry_usb" and "USB drive full" in r.sent[-1][2], r.sent)
    r.step(seconds=600)
    check("Sentry USB full: once", len(r.sent) == 1, r.sent)

    # 17. lights left on while parked
    r = Rig()
    r.step(lights_on=["headlights"])
    r.step(seconds=9 * 60)
    check("lights: not before the set minutes", not r.sent, r.sent)
    r.step(seconds=120)
    check("lights: alert", r.sent and r.sent[-1][1] == "Headlights left on", r.sent)
    r2 = Rig()
    r2.step(power="drive", gear="drive", speed=50, odo=101, lights_on=["headlights"])
    r2.step(seconds=900, odo=110)
    check("lights: no alert while driving", not [x for x in r2.sent if x[0] == "lights"], r2.sent)

    # 18. the car's own battery warnings
    r = Rig()
    r.step(critical_charge=True, soc=4.0)
    check("critical battery: urgent alert", r.sent and r.sent[-1][1] == "Battery is critically low", r.sent)
    r.step(battery_warning=True)
    check("battery health warning: alert", r.sent[-1][1] == "The car reports a battery warning", r.sent)
    r.step(battery_warning=True)
    check("battery health warning: once a day", len([x for x in r.sent if x[1] == "The car reports a battery warning"]) == 1)

    # 19. powertrain message
    r = Rig()
    r.step(powertrain_message=7)
    check("powertrain message: alert with the code", r.sent and r.sent[-1][0] == "fault" and "message 7" in r.sent[-1][2], r.sent)
    r = Rig()
    r.step(fault="derate", powertrain_message="reduced_power")
    check("fault alert includes the car's message", r.sent and "reduced power" in r.sent[-1][2], r.sent)

    # 20. the new alerts are on by default and can be switched off
    r = Rig()
    new = ("battery_warning", "keep_climate", "sentry_usb", "lights")
    check("new alerts on by default", all(r.settings.alert_on(k) for k in new))
    r.settings.update({"alerts": {"lights": False}})
    check("lights alert can be switched off", not r.settings.alert_on("lights") and r.settings.alert_on("keep_climate"))


if __name__ == "__main__":
    scenarios()
    print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
    sys.exit(1 if FAILS else 0)
