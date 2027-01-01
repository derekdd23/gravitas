"""Turns a stream of snapshots into trips, charging sessions, daily records and alerts."""

import math
import time
from datetime import datetime

from .settings import local_zone
from .snapshot import KEEP_CLIMATE_ON

DRIVE_GEARS = {"drive", "reverse", "neutral"}
CHARGE_DONE_STATES = {"cable_connected", "charging_end_ok", "not_connected", "charging_end_error",
                      "evse_malfunction", "authentication_failure", "charging_stopped"}
CHARGE_ERRORS = {"charging_end_error", "evse_malfunction", "authentication_failure"}
ALARM_STATES = {"pre_alarm", "tilt", "shock", "intrusion", "panic_mode"}
OCCUPANT_STATES = {"stage_1", "stage_2", "stage_3"}
LIVING_STATES = {"level_1_warning", "level_2_warning", "level_3_warning"}

CHARGE_END_SECONDS = 300    # not charging this long ends a session when the car gives no clear reason
MIN_TRIP_KM = 0.1
BAR_PER_PSI = 0.0689476


def distance_m(lat1, lon1, lat2, lon2):
    if None in (lat1, lon1, lat2, lon2):
        return math.inf
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def keep(s):
    """The few values a trip or charge needs to remember about a moment."""
    return {k: s.get(k) for k in ("ts", "odo", "kwh", "soc", "lat", "lon", "session_kwh", "limit", "outside_c")}


def fmt_duration(seconds):
    minutes = int(round(seconds / 60))
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60}h {minutes % 60}m"


class Tracker:
    def __init__(self, db, settings, alert, namer=None):
        """alert(key, title, body, level) is async; namer(kind, row_id) schedules place lookups."""
        self.db = db
        self.settings = settings
        self.alert = alert
        self.namer = namer or (lambda *a: None)
        self._closed_trip = None
        self.state = db.get("tracker", {}) or {}
        self.state.setdefault("alerts", {})
        self.state.setdefault("once", [])

    def save(self):
        self.db.put("tracker", self.state)

    # ---------------------------------------------------------------- places
    def home(self):
        return self.settings["home"]

    def at_home(self, lat, lon):
        home = self.home()
        return bool(home) and distance_m(lat, lon, home["lat"], home["lon"]) <= self.settings["home_radius_m"]

    # ---------------------------------------------------------------- main
    async def process(self, s):
        prev = self.state.get("prev")
        self._closed_trip = None
        out = []
        out += await self._trips(s, prev)
        out += await self._charges(s, prev)
        trip = self.state.get("trip")
        charge = self.state.get("charge")
        self.db.add_sample(s, trip["id"] if trip else self._closed_trip, charge["id"] if charge else None)
        self.db.upsert_day(datetime.fromtimestamp(s["ts"], local_zone()).strftime("%Y-%m-%d"), s)
        out += self._rules(s, prev)
        self.state["prev"] = s
        self.save()
        for item in out:
            await self.alert(*item)
        return out

    def mode(self):
        """What the car is doing, for choosing how often to check."""
        prev = self.state.get("prev") or {}
        if self.state.get("trip"):
            return "driving"
        if self.state.get("charge"):
            return "charging"
        if prev.get("power") in (None, "sleep", "unknown"):
            return "asleep"
        return "awake"

    # ---------------------------------------------------------------- trips
    @staticmethod
    def driving(s):
        return s.get("gear") in DRIVE_GEARS or (s.get("power") == "drive" and (s.get("speed") or 0) > 1)

    async def _trips(self, s, prev):
        out = []
        trip = self.state.get("trip")
        if self.driving(s) and not trip:
            trip = self._open_trip(s, prev)
            if self.at_home(trip["start"]["lat"], trip["start"]["lon"]):
                out.append(("home", "Left home", self._soc_line(s), "low"))
        if trip:
            if self.driving(s):
                trip["parked"] = None
                trip["last"] = keep(s)
                trip["max_speed"] = max(trip.get("max_speed") or 0, s.get("speed") or 0)
                if s.get("batt_kw") is not None:
                    trip["peak_kw"] = max(trip.get("peak_kw") or 0, -s["batt_kw"])
                    trip["regen_kw"] = max(trip.get("regen_kw") or 0, s["batt_kw"])
                if s.get("drive_mode") and s["drive_mode"] not in trip["modes"]:
                    trip["modes"].append(s["drive_mode"])
                if s.get("outside_c") is not None:
                    trip["temps"].append(s["outside_c"])
            else:
                if not trip.get("parked"):
                    trip["parked"] = keep(s)
                long_enough = s["ts"] - trip["parked"]["ts"] >= self.settings["trip_stop_seconds"]
                if long_enough or s.get("charge_state") == "charging" or s.get("power") in ("sleep", "sleep_charge"):
                    out += self._close_trip(trip)
                    trip = None
        self.state["trip"] = trip
        return out

    def _open_trip(self, s, prev):
        base = s
        start_ts = s["ts"]
        if prev and not self.driving(prev) and s["ts"] - prev["ts"] < 1800:
            base = prev
            moved = (s.get("odo") or 0) - (prev.get("odo") or 0)
            if moved > 0.05:
                # The trip began between checks: estimate when from the distance already driven.
                start_ts = max(prev["ts"], s["ts"] - moved / 35.0 * 3600)
        start = keep(base)
        start["ts"] = start_ts
        if start.get("lat") is None:
            start["lat"], start["lon"] = s.get("lat"), s.get("lon")
        row_id = self.db.insert("trips", {
            "start_ts": start_ts, "start_odo": start["odo"], "start_kwh": start["kwh"], "start_soc": start["soc"],
            "start_lat": start["lat"], "start_lon": start["lon"],
        })
        if base is prev:
            # The parked point just before the drive is the trip's first map point.
            self.db.run("UPDATE samples SET trip_id=? WHERE ts=?", row_id, prev["ts"])
        return {"id": row_id, "start": start, "last": keep(s), "parked": None, "max_speed": s.get("speed") or 0,
                "peak_kw": 0, "regen_kw": 0, "modes": [s["drive_mode"]] if s.get("drive_mode") else [], "temps": []}

    def _close_trip(self, trip):
        self._closed_trip = trip["id"]
        end = trip.get("parked") or trip["last"]
        start = trip["start"]
        dist = (end.get("odo") or 0) - (start.get("odo") or 0)
        if dist < MIN_TRIP_KM:
            self._closed_trip = None
            self.db.run("UPDATE samples SET trip_id=NULL WHERE trip_id=?", trip["id"])
            self.db.run("DELETE FROM trips WHERE id=?", trip["id"])
            return []
        used = None
        if start.get("kwh") is not None and end.get("kwh") is not None:
            used = start["kwh"] - end["kwh"]
            if used < 0 and dist > 1:
                used = None     # charged during a gap in the data; energy unknown
        temps = trip["temps"] or [t for t in (start.get("outside_c"), end.get("outside_c")) if t is not None]
        self.db.update("trips", trip["id"], {
            "end_ts": end["ts"], "end_odo": end["odo"], "end_kwh": end["kwh"], "end_soc": end["soc"],
            "end_lat": end["lat"], "end_lon": end["lon"],
            "max_speed": trip.get("max_speed"), "peak_kw": trip.get("peak_kw"), "regen_kw": trip.get("regen_kw"),
            "outside": round(sum(temps) / len(temps), 1) if temps else None,
            "modes": ",".join(trip["modes"]),
            "cost": round(max(used, 0) * self.settings.rate_at(end["ts"]), 2) if used is not None else None,
        })
        self.namer("trip", trip["id"])
        out = []
        if self.at_home(end.get("lat"), end.get("lon")) and not self.at_home(start.get("lat"), start.get("lon")):
            out.append(("home", "Arrived home", f"{self._soc_line(end)} after {dist / 1.609344:.1f} mi", "low"))
        return out

    # ---------------------------------------------------------------- charging
    async def _charges(self, s, prev):
        out = []
        ch = self.state.get("charge")
        cs = s.get("charge_state")
        if cs == "not_connected" or self.driving(s):
            self.state["plug"] = None
        if cs == "charging" and not ch:
            ch = self._open_charge(s)
        if ch:
            self._add_energy(ch, s)
            if cs == "charging":
                ch["stopped"] = None
                ch["last"] = keep(s)
                if s.get("charge_kw") is not None:
                    ch["max_kw"] = max(ch.get("max_kw") or 0, s["charge_kw"])
                if s.get("amps"):
                    ch["amps"] = s["amps"]
                if s.get("energy_type") in ("ac", "dc"):
                    ch["energy_type"] = s["energy_type"]
            else:
                if not ch.get("stopped"):
                    ch["stopped"] = s["ts"]
                if cs in CHARGE_DONE_STATES or s["ts"] - ch["stopped"] >= CHARGE_END_SECONDS or self.driving(s):
                    out += self._close_charge(ch, s)
                    ch = None
        self.state["charge"] = ch
        return out

    def _open_charge(self, s):
        plug = self.state.get("plug")
        if plug and abs((s.get("odo") or 0) - (plug.get("odo") or 0)) < 0.05:
            row = self.db.one("SELECT * FROM charges WHERE id=?", plug["id"])
            if row:
                # Charging resumed on the same plug-in: carry on with the same session.
                return {"id": row["id"], "start": {"ts": row["start_ts"], "soc": row["start_soc"], "kwh": row["start_kwh"]},
                        "at_home": bool(row["at_home"]), "added": row["added_kwh"] or 0, "cost": row["cost"] or 0,
                        "last_session_kwh": row["last_session_kwh"] or 0, "max_kw": row["max_kw"] or 0,
                        "amps": row["amps"], "energy_type": row["energy_type"], "last": keep(s), "stopped": None,
                        "lat": row["lat"], "lon": row["lon"]}
        lat, lon = s.get("lat"), s.get("lon")
        prev = self.state.get("prev") or {}
        if lat is None:
            lat, lon = prev.get("lat"), prev.get("lon")
        at_home = self.at_home(lat, lon)
        row_id = self.db.insert("charges", {
            "start_ts": s["ts"], "start_soc": s.get("soc"), "start_kwh": s.get("kwh"), "limit_pct": s.get("limit"),
            "lat": lat, "lon": lon, "at_home": int(at_home), "place": "Home" if at_home else None,
            "energy_type": s.get("energy_type"), "odo": s.get("odo"), "added_kwh": 0,
        })
        if not at_home:
            self.namer("charge", row_id)
        # Lucid keeps showing the last session's total until a new session starts. When there was no
        # earlier total, or the number already dropped below it, this session counts from zero.
        current, before = s.get("session_kwh"), prev.get("session_kwh")
        stale = current is not None and before and current >= before - 0.01
        baseline = current if stale else 0
        return {"id": row_id, "start": keep(s), "at_home": at_home, "added": 0.0, "cost": 0.0,
                "last_session_kwh": baseline, "max_kw": s.get("charge_kw") or 0,
                "amps": s.get("amps"), "energy_type": s.get("energy_type"), "last": keep(s), "stopped": None,
                "lat": lat, "lon": lon}

    def _add_energy(self, ch, s):
        current = s.get("session_kwh")
        if current is None:
            return
        last = ch.get("last_session_kwh") or 0
        delta = current - last if current >= last else current
        if delta <= 0 or delta > 400:
            ch["last_session_kwh"] = current
            return
        ch["added"] += delta
        rate = self.settings.rate_at(s["ts"]) if ch["at_home"] else self.settings["public_rate"]
        ch["cost"] += delta * rate
        ch["last_session_kwh"] = current

    def _close_charge(self, ch, s):
        cs = s.get("charge_state")
        end = keep(s) if s.get("soc") is not None else ch["last"]
        start = ch["start"]
        limit = s.get("limit") or end.get("limit")
        added = ch["added"]
        note = None
        if added < 0.1 and start.get("kwh") is not None and end.get("kwh") is not None and end["kwh"] - start["kwh"] > 0.3:
            added = end["kwh"] - start["kwh"]
            rate = self.settings.rate_at(end["ts"]) if ch["at_home"] else self.settings["public_rate"]
            ch["cost"] = added * rate
            note = "from battery level"
        if cs in CHARGE_ERRORS:
            reason = "error"
        elif cs == "not_connected" or self.driving(s):
            reason = "unplugged"
        elif limit and end.get("soc") is not None and end["soc"] >= limit - 1.5:
            reason = "limit"
        else:
            reason = "stopped"
        self.db.update("charges", ch["id"], {
            "end_ts": ch["last"]["ts"] if reason == "unplugged" else (ch.get("stopped") or s["ts"]),
            "end_soc": end.get("soc"), "end_kwh": end.get("kwh"), "limit_pct": limit,
            "added_kwh": round(added, 3), "max_kw": ch.get("max_kw"), "amps": ch.get("amps"),
            "energy_type": ch.get("energy_type"), "cost": round(ch["cost"], 2), "rate_note": note,
            "end_reason": reason, "last_session_kwh": ch.get("last_session_kwh"),
        })
        self.state["plug"] = None if reason == "unplugged" else {"id": ch["id"], "odo": s.get("odo")}
        took = fmt_duration(s["ts"] - start["ts"])
        where = "" if ch["at_home"] else " (public)"
        miles = self._range_mi(s)
        if reason == "limit":
            return [("charge_done", f"Charged to {end['soc']:.0f}%",
                     f"{miles} · added {added:.1f} kWh in {took}{where} · about {self.settings.money(ch['cost'])}", "default")]
        said = s.get("charge_status")
        said = f" The car says: {str(said).replace('_', ' ')}." if said not in (None, "default", "unknown") else ""
        if reason == "error":
            return [("charge_problem", "Charging failed",
                     f"Stopped at {end['soc']:.0f}% ({cs.replace('_', ' ')}) after adding {added:.1f} kWh.{said}", "high")]
        if reason == "stopped":
            return [("charge_problem", f"Charging stopped at {end['soc']:.0f}%",
                     (f"Your limit is {limit:.0f}%. Added {added:.1f} kWh in {took}. Still plugged in."
                      if limit else f"Added {added:.1f} kWh in {took}.") + said, "default")]
        return []

    # ---------------------------------------------------------------- alerts
    def _range_mi(self, s):
        km = s.get("range_km")
        return f"{km / 1.609344:.0f} mi range" if km else "range unknown"

    def _soc_line(self, s):
        return f"Battery {s.get('soc') or 0:.0f}%"

    def _hold(self, key, active, ts, delay=0):
        """True once, when `active` has held for `delay` seconds. Re-arms when it stops."""
        rec = self.state["alerts"].get(key)
        if active:
            if rec is None:
                rec = self.state["alerts"][key] = {"since": ts, "fired": False}
            if not rec["fired"] and ts - rec["since"] >= delay:
                rec["fired"] = True
                return True
        elif rec is not None:
            self.state["alerts"].pop(key, None)
        return False

    def _once(self, key):
        if key in self.state["once"]:
            return False
        self.state["once"] = (self.state["once"] + [key])[-60:]
        return True

    def _rules(self, s, prev):
        cfg = self.settings
        ts = s["ts"]
        out = []
        parked = not self.state.get("trip") and s.get("gear") in ("park", None, "unknown")
        where = "at home" if self.at_home(s.get("lat"), s.get("lon")) else "away from home"

        if self._hold("unlocked", parked and s.get("lock_state") == "unlocked", ts, cfg["unlocked_minutes"] * 60):
            out.append(("unlocked", "Car is unlocked", f"Unlocked for {cfg['unlocked_minutes']} minutes, parked {where}", "high"))

        if self._hold("open", parked and bool(s.get("open")), ts, cfg["open_minutes"] * 60):
            names = s["open"]
            text = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
            out.append(("open", f"{text[0].upper()}{text[1:]} {'is' if len(names) == 1 else 'are'} open",
                        f"Open for {cfg['open_minutes']} minutes, parked {where}", "high"))

        soc = s.get("soc")
        if soc is not None:
            was_low = self.state["alerts"].get("low", {}).get("fired")
            threshold = cfg["low_below"] + (3 if was_low else 0)
            if self._hold("low", soc < threshold and s.get("charge_state") != "charging", ts):
                out.append(("low", f"Battery is at {soc:.0f}%", self._range_mi(s), "high"))

        now_local = datetime.fromtimestamp(ts, local_zone())
        if (soc is not None and parked and now_local.hour >= cfg["plugin_hour"] and soc < cfg["plugin_below"]
                and s.get("charge_state") in ("not_connected", None, "unknown")
                and self.at_home(s.get("lat"), s.get("lon"))
                and self._once("plugin:" + now_local.strftime("%Y-%m-%d"))):
            out.append(("plugin", "Not plugged in", f"Battery is at {soc:.0f}% ({self._range_mi(s)})", "default"))

        tires = [v for v in (s.get("tires") or {}).values() if v]
        limit_bar = cfg["tire_below_psi"] * BAR_PER_PSI
        was_low = self.state["alerts"].get("tire", {}).get("fired")
        low_tire = bool(tires) and min(tires) < limit_bar + (0.1 if was_low else 0)
        if self._hold("tire", low_tire or bool(s.get("tire_warn")), ts, 300):
            psi = min(tires) / BAR_PER_PSI if tires else None
            out.append(("tire", "Check your tires",
                        f"Lowest tire is {psi:.0f} psi" if psi else "The car reports a tire warning", "high"))
        if s.get("tire_sensor") and self._once("tiresensor:" + now_local.strftime("%Y-%m")):
            out.append(("tire", "Tire sensor problem", "The car reports a faulty tire pressure sensor", "default"))

        if self._hold("alarm", s.get("alarm") in ALARM_STATES or s.get("sentry_threat") in ("level_two", "level_three"), ts):
            what = s.get("alarm") if s.get("alarm") in ALARM_STATES else "sentry " + (s.get("sentry_threat") or "")
            out.append(("alarm", "Alarm triggered", f"The car reports: {what.replace('_', ' ')}, {where}", "urgent"))

        if self._hold("occupant", s.get("occupant") in OCCUPANT_STATES or s.get("living") in LIVING_STATES, ts):
            out.append(("occupant", "Someone may be left in the car",
                        f"The car's occupant detection is warning ({where})", "urgent"))

        if s.get("sw_update"):
            version = s.get("sw_available") or "new"
            if self._once("update:" + version):
                out.append(("update", f"Software {version} is ready" if version != "new" else "A software update is ready",
                            "Install it from the car or the Lucid app", "default"))
        if prev and prev.get("sw") and s.get("sw") and prev["sw"] != s["sw"] and self._once("installed:" + s["sw"]):
            out.append(("update", f"Software {s['sw']} installed", f"Updated from {prev['sw']}", "default"))

        message = self._powertrain_message(s)
        fault = s.get("fault")
        if fault not in (None, "normal", "unknown") and self._once(f"fault:{fault}:" + now_local.strftime("%Y-%m-%d")):
            out.append(("fault", "The car reports a fault", f"Battery/powertrain status: {str(fault).replace('_', ' ')}"
                        + (f". The car's message: {message}" if message else ""), "high"))
        elif message and self._once(f"ptmsg:{message}:" + now_local.strftime("%Y-%m-%d")):
            out.append(("fault", "The car shows a powertrain message", message, "high"))

        if self._hold("critical", bool(s.get("critical_charge")) and s.get("charge_state") != "charging", ts):
            out.append(("battery_warning", "Battery is critically low",
                        f"{self._soc_line(s)} · {self._range_mi(s)}. Charge as soon as you can.", "urgent"))
        if s.get("battery_warning") and self._once("battwarn:" + now_local.strftime("%Y-%m-%d")):
            out.append(("battery_warning", "The car reports a battery warning",
                        "The battery health warning is on. Check the car or the Lucid app.", "high"))

        kc, was = s.get("keep_climate"), (prev or {}).get("keep_climate")
        pet = was == "pet_mode_on" or kc == "pet_mode_on"
        if was in KEEP_CLIMATE_ON and kc not in KEEP_CLIMATE_ON and kc is not None:
            out.append(("keep_climate", "Pet mode switched off" if was == "pet_mode_on" else "Keep Climate switched off",
                        f"Inside it's {self._temp(s.get('inside_c'))}, {where}. {self._soc_line(s)}.",
                        "urgent" if was == "pet_mode_on" else "high"))
        if self._hold("climate_limited", kc in KEEP_CLIMATE_ON and bool(s.get("climate_limited")), ts):
            out.append(("keep_climate", f"{'Pet mode' if pet else 'Keep Climate'} is limited",
                        f"The car is limiting climate (often a low battery). Inside it's {self._temp(s.get('inside_c'))}. "
                        f"{self._soc_line(s)}.", "urgent" if pet else "high"))

        usb_problem = [r for r in (s.get("sentry_paused") or []) if r.startswith("USB")]
        if self._hold("sentry_usb", bool(usb_problem), ts, 600):
            out.append(("sentry_usb", "Sentry can't record", f"The car reports: {usb_problem[0]}. Sentry is paused until "
                        "the USB drive is emptied or replaced.", "high"))

        if self._hold("lights", parked and bool(s.get("lights_on")), ts, cfg["open_minutes"] * 60):
            names = " and ".join(s["lights_on"])
            out.append(("lights", f"{names[0].upper()}{names[1:]} left on",
                        f"On for {cfg['open_minutes']} minutes, parked {where}", "high"))
        return out

    @staticmethod
    def _powertrain_message(s):
        """The car's own powertrain message, if it shows one."""
        msg, notice = s.get("powertrain_message"), s.get("powertrain_notice")
        if msg not in (None, "unknown", "blank_no_message"):
            return f"message {msg}" if str(msg).isdigit() else str(msg).replace("_", " ")
        if notice not in (None, "unknown", "none"):
            return f"notice {notice}" if str(notice).isdigit() else str(notice).replace("_", " ")
        return None

    def _temp(self, c):
        if c is None:
            return "unknown"
        return f"{c * 9 / 5 + 32:.0f}°F" if self.settings["units"] == "us" else f"{c:.0f}°C"

    def app_problem(self, active, message):
        """Returns an alert tuple when the app has been unable to reach Lucid for a while."""
        if self._hold("app", active, time.time(), 1800):
            self.save()
            return ("app", "Gravitas can't reach Lucid", message, "default")
        self.save()
        return None
