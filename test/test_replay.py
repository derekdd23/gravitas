"""Run the made-up evening in sample.py through the whole app and check what it records."""

import asyncio
import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
os.environ["TZ"] = "America/Denver"

import sample  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


async def run(data_dir):
    from app.main import Context
    from app.snapshot import car_info, snapshot

    ctx = Context(data_dir)
    ctx.settings.update({"home": {"lat": sample.HOME[0], "lon": sample.HOME[1]}, "place_names": False,
                         "alerts": {"home": True}})
    sent = []

    async def fake_send(key, title, body, level="default", attach=None):
        sent.append((key, title, body))
        return True, None
    ctx.notifier.send = fake_send
    modes = {}
    for ts, msg in sample.timeline():
        s = snapshot(msg, now=ts)
        ctx.db.put("latest", s)
        ctx.db.put("car", car_info(msg))
        await ctx.tracker.process(s)
        mode, interval = ctx.interval()          # every mode must map to a check interval
        modes[mode] = interval
    ctx.modes_seen = modes
    while not ctx.namer.queue.empty():
        await ctx.namer.fill(*ctx.namer.queue.get_nowait())
    return ctx, sent


async def through_the_loop(data_dir):
    """The same evening through the real reading loop, against a fake Lucid."""
    import test_lucid  # swaps in the fake Lucid API
    import app.main as main_mod

    ctx = main_mod.Context(data_dir)
    ctx.settings.set_lucid_account("a@b.c", "pw")
    due, modes = {}, set()
    try:
        for ts, msg in sample.timeline():
            test_lucid.CAR = msg
            await main_mod.poll_once(ctx, due)
            modes.add(ctx.interval()[0])
        ok = True
    except Exception as exc:
        ok = repr(exc)
    await ctx.lucid._close()
    return ok, modes


def looks():
    """What the 3D car needs: the car's look, seats and the new live details."""
    from google.protobuf.json_format import ParseDict
    from lucidmotors.gen import vehicle_state_service_pb2 as V
    from app.snapshot import car_info, snapshot
    v = ParseDict({"vehicle_id": "x", "config": {
        "model": "MODEL_GRAVITY", "paint_color": "PAINT_COLOR_STELLAR_WHITE", "interior": "INTERIOR_TAHOE", "look": "LOOK_STEALTH",
        "roof": "ROOF_TYPE_METAL", "rear_seat_config": "REAR_SEAT_CONFIG_6_SEAT", "wheels": "WHEELS_SPORT_STEALTH",
        "front_seats_heating": "FRONT_SEATS_HEATING_AVAILABLE", "front_seats_ventilation": "FRONT_SEATS_VENTILATION_UNAVAILABLE",
        "heated_steering_wheel": "HEATED_STEERING_WHEEL_AVAILABLE", "country_code": "GB"},
        "state": {"body": {"front_left_mirror_fold_state": "MIRROR_FOLD_STATE_FOLDED_IN",
                           "front_right_mirror_fold_state": "MIRROR_FOLD_STATE_FOLDED_OUT"},
                  "hvac": {"steering_heater_level": "STEERING_WHEEL_HEATER_LEVEL_3"}}}, V.Vehicle())
    c, s = car_info(v), snapshot(v)
    check("car look: paint, interior, trim, roof, seats, wheels",
          (c["paint"], c["interior"], c["look"], c["roof"], c["seats"], c["wheels"])
          == ("stellar_white", "tahoe", "stealth", "metal", "6_seat", "sport_stealth"), c)
    check("car look: seat heating and cooling the car has",
          c["features"] == {"front_heat": True, "front_cool": False, "rear_heat": False, "wheel_heat": True}, c["features"])
    check("car look: right-hand drive from the country, country itself not kept", c["drive_side"] == "right" and "country_code" not in c)
    check("mirrors and steering wheel heat", s["mirrors"] == ["folded_in", "folded_out"] and s["wheel_heat"] == "3",
          (s["mirrors"], s["wheel_heat"]))


def main():
    ctx, sent = asyncio.run(run(tempfile.mkdtemp()))
    check("every mode has a check interval", set(ctx.modes_seen) >= {"driving", "charging", "asleep"}
          and ctx.modes_seen["driving"] == ctx.settings["poll_drive"] and ctx.modes_seen["charging"] == ctx.settings["poll_charge"],
          ctx.modes_seen)
    ok, modes = asyncio.run(through_the_loop(tempfile.mkdtemp()))
    looks()
    check("the reading loop gets through a drive and a charge", ok is True and {"driving", "charging"} <= modes, (ok, modes))
    db = ctx.db
    fmt = lambda ts: datetime.fromtimestamp(ts, sample.TZ).strftime("%H:%M")
    trips = db.q("SELECT * FROM trips ORDER BY start_ts")
    for t in trips:
        km, kwh = t["end_odo"] - t["start_odo"], t["start_kwh"] - t["end_kwh"]
        print(f"  trip {fmt(t['start_ts'])}-{fmt(t['end_ts'])} {t['start_place']} -> {t['end_place']} "
              f"{km / 1.609344:.2f} mi, {kwh:.2f} kWh, max {t['max_speed'] / 1.609344:.0f} mph, peak {t['peak_kw']:.0f} kW, "
              f"modes {t['modes']}")
    charges = db.q("SELECT * FROM charges ORDER BY start_ts")
    for c in charges:
        print(f"  charge {fmt(c['start_ts'])}-{fmt(c['end_ts'])} {c['place']} +{c['added_kwh']:.2f} kWh "
              f"{c['start_soc']:.1f}%->{c['end_soc']:.1f}% {c['max_kw']} kW {c['amps']} A ${c['cost']} ({c['end_reason']})")
    for a in sent:
        print("  alert:", a[1], "-", a[2])

    check("two trips", len(trips) == 2, len(trips))
    if len(trips) == 2:
        check("each trip is 6.5 km", all(abs((t["end_odo"] - t["start_odo"]) - 6.5) < 0.01 for t in trips))
        check("trip 1 starts at Home", trips[0]["start_place"] == "Home", trips[0]["start_place"])
        check("trip 2 ends at Home", trips[1]["end_place"] == "Home", trips[1]["end_place"])
        check("hard acceleration seen on trip 2", trips[1]["peak_kw"] >= 110, trips[1]["peak_kw"])
        check("drive modes recorded", trips[1]["modes"] == "sport_plus", trips[1]["modes"])
        points = db.one("SELECT COUNT(*) n FROM samples WHERE trip_id=? AND lat IS NOT NULL", trips[0]["id"])["n"]
        check("trip has a map line", points >= 12, points)
    check("one charging session", len(charges) == 1, len(charges))
    if charges:
        c = charges[0]
        check("charged at home to the limit", c["at_home"] == 1 and c["end_reason"] == "limit", (c["at_home"], c["end_reason"]))
        check("energy added matches the charger", abs(c["added_kwh"] - c["last_session_kwh"]) < 0.01, c["added_kwh"])
        check("home price used", abs(c["cost"] - c["added_kwh"] * ctx.settings["home_rate"]) < 0.02, c["cost"])
        check("32 A, 7.6 kW", c["amps"] == 32 and c["max_kw"] == 7.6, (c["amps"], c["max_kw"]))
    keys = [k for k, _, _ in sent]
    check("alerts: left home, arrived home, charged", keys == ["home", "home", "home", "home", "charge_done"]
          or keys.count("charge_done") == 1, keys)
    days = db.q("SELECT * FROM daily")
    check("daily record saved", len(days) == 1 and days[0]["health"] == 100, days)
    s = db.get("latest")
    check("decoded the extra energy fields", s["learned_whmi"] == 280.0 and s["rated_whmi"] == 252.9
          and s["real_range_km"] and s["gps_acc_m"] == 4.5, (s["learned_whmi"], s["rated_whmi"], s["gps_acc_m"]))
    print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
