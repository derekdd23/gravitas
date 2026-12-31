"""A made-up evening for testing: drive to a store and back, then charge at home.

Nothing here comes from a real car. Places are in downtown Denver, the car is a
Gravity Touring, and every number is invented but realistic.
"""

import math
import struct
from datetime import datetime
from zoneinfo import ZoneInfo

from google.protobuf.json_format import ParseDict
from lucidmotors.gen import vehicle_state_service_pb2

TZ = ZoneInfo("America/Denver")
HOME = (39.7392, -104.9903)
STORE = (39.7680, -104.9530)
RATED_WH_MI = 252.9       # what the dashboard range is based on
LEARNED_WH_MI = 280.0     # the car's running average of "your" driving
CAPACITY = 84.6


def _varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _field(number, wire, payload):
    return _varint(number << 3 | wire) + payload


def _double(number, value):
    return _field(number, 1, struct.pack("<d", value))


def _message(number, body):
    return _field(number, 2, _varint(len(body)) + body)


def vehicle(ts, s):
    """One Vehicle message from a small dict of made-up values."""
    kwh = s["kwh"]
    data = {
        "vehicle_id": "sample-vehicle",
        "config": {"vin": "SAMPLEVIN00000001", "model": "MODEL_GRAVITY", "variant": "MODEL_VARIANT_TOURING",
                   "nickname": "", "ema_id": "SAMPLE-EMA"},
        "state": {
            "last_updated_ms": str(int(ts * 1000)),
            "cloud_connection": "CLOUD_CONNECTION_CONNECTED",
            "power": "POWER_STATE_" + s["power"],
            "gear_position": "GEAR_" + s["gear"],
            "drive_mode": "DRIVE_MODE_" + s.get("mode", "COMFORT"),
            "battery": {"charge_percent": kwh / CAPACITY * 100, "kwhr": kwh, "capacity_kwhr": CAPACITY,
                        "remaining_range": kwh / (RATED_WH_MI / 1000) * 1.609344, "battery_health_level": 100.0,
                        "min_cell_temp": 24.0, "max_cell_temp": 25.0},
            "chassis": {"speed": s.get("speed", 0.0), "odometer_km": s["odo"], "software_version": "3.7.3",
                        "front_left_tire_pressure_bar": 2.95, "front_right_tire_pressure_bar": 2.95,
                        "rear_left_tire_pressure_bar": 3.0, "rear_right_tire_pressure_bar": 3.0},
            "gps": {"location": {"latitude": s["lat"], "longitude": s["lon"]}, "elevation": 160900},
            "cabin": {"interior_temp": 23.0, "exterior_temp": 27.0},
            "body": {"door_locks": "LOCK_STATE_" + ("LOCKED" if s.get("locked", True) else "UNLOCKED")},
            "alarm": {"status": "ALARM_STATUS_ARMED" if s.get("locked", True) else "ALARM_STATUS_DISARMED"},
            "charging": {"charge_state": "CHARGE_STATE_" + s.get("charge", "NOT_CONNECTED"),
                         "charge_limit_percent": 80, "energy_ac_current_limit": 32,
                         "charge_rate_kwh_precise": s.get("charge_kw", 0.0),
                         "charge_session_kwh": s.get("session_kwh", 0.0),
                         "energy_type": "ENERGY_TYPE_AC" if s.get("charge", "").startswith("CHARG") else "ENERGY_TYPE_UNKNOWN"},
        },
    }
    msg = ParseDict(data, vehicle_state_service_pb2.Vehicle(), ignore_unknown_fields=True)
    # Field 31 of the state: energy values the published definitions don't name yet.
    energy = (_field(1, 0, _varint(3)) +
              _double(2, kwh / (LEARNED_WH_MI / 1000) * 1.609344) +
              _double(3, RATED_WH_MI) + _double(4, LEARNED_WH_MI) + _double(5, s.get("batt_kw", 0.0)))
    gps_number = msg.state.DESCRIPTOR.fields_by_name["gps"].number
    msg.state.MergeFromString(_message(31, energy) + _message(gps_number, _double(6, 450.0)))
    return msg


def _route(a, b, f):
    bend = 0.003 * math.sin(math.pi * f)
    return a[0] + (b[0] - a[0]) * f + bend, a[1] + (b[1] - a[1]) * f - bend


def timeline():
    """[(timestamp, Vehicle)] for the whole evening."""
    t = datetime(2026, 6, 15, 17, 0, tzinfo=TZ).timestamp()
    s = {"power": "SLEEP", "gear": "PARK", "odo": 1000.0, "kwh": 61.0, "lat": HOME[0], "lon": HOME[1]}
    out = []

    def snap(seconds, **changes):
        nonlocal t
        t += seconds
        s.update(changes)
        out.append((t, vehicle(t, s)))

    snap(0)
    snap(180, power="ACCESSORY", locked=False)
    for leg, (a, b, mode) in enumerate([(HOME, STORE, "COMFORT"), (STORE, HOME, "SPORT_PLUS")]):
        start_odo, steps = s["odo"], 12
        for i in range(1, steps + 1):
            f = i / steps
            speed = 35 + 30 * math.sin(math.pi * f)
            kw = -110.0 if (leg == 1 and i == 2) else -(8 + speed / 5)
            lat, lon = _route(a, b, f)
            snap(60, power="DRIVE", gear="DRIVE", mode=mode, speed=speed, batt_kw=kw, lat=lat, lon=lon,
                 odo=start_odo + 6.5 * f, kwh=s["kwh"] - 0.095, locked=True)
        snap(60, power="ACCESSORY", gear="PARK", speed=0.0, batt_kw=0.0, locked=False)
        if leg == 0:
            snap(180, locked=True, power="WINK")
            snap(180)
            snap(180, power="ACCESSORY", locked=False)
    snap(120, power="ACCESSORY", charge="CABLE_CONNECTED", locked=True)
    session = 0.0
    while s["kwh"] / CAPACITY * 100 < 80:
        session += 7.6 / 60
        snap(60, power="SLEEP_CHARGE", charge="CHARGING", charge_kw=7.6, batt_kw=7.0, session_kwh=session,
             kwh=min(s["kwh"] + 7.0 / 60, CAPACITY * 0.8))
    snap(60, power="SLEEP", charge="CABLE_CONNECTED", charge_kw=0.0, batt_kw=0.0)
    snap(600)
    return out
