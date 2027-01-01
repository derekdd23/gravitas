"""Turn Lucid's vehicle message into a plain dict of the values the app uses.

Units stay as Lucid sends them (km, km/h, kWh, kW, degrees C, bar); the web
page converts for display. Values Lucid's published definitions don't cover
yet (the "unknown fields" the probe found) are decoded here too.
"""

import struct
import time

from google.protobuf import unknown_fields
from google.protobuf.json_format import MessageToDict


# ------------------------------------------------- fields the library lacks

def _varint(data, i):
    shift = result = 0
    while True:
        byte = data[i]
        i += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, i
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def _parse(data):
    """Raw protobuf bytes -> {field_number: first value}. Nested messages become dicts."""
    out = {}
    i = 0
    while i < len(data):
        key, i = _varint(data, i)
        number, wire = key >> 3, key & 7
        if number == 0:
            raise ValueError("field 0")
        if wire == 0:
            value, i = _varint(data, i)
        elif wire == 1:
            value = struct.unpack("<d", data[i:i + 8])[0]
            i += 8
        elif wire == 5:
            value = struct.unpack("<f", data[i:i + 4])[0]
            i += 4
        elif wire == 2:
            length, i = _varint(data, i)
            raw = bytes(data[i:i + length])
            i += length
            try:
                value = _parse(raw) if raw else {}
            except (ValueError, IndexError, struct.error):
                value = raw
        else:
            raise ValueError("wire type")
        if i > len(data):
            raise ValueError("truncated")
        out.setdefault(number, value)
    return out


def unknown(msg):
    """{field_number: value} for the fields of msg the library doesn't define."""
    out = {}
    try:
        for uf in unknown_fields.UnknownFieldSet(msg):
            wire = uf.wire_type
            if wire == 0:
                value = uf.data
            elif wire == 1:
                value = struct.unpack("<d", struct.pack("<Q", uf.data))[0]
            elif wire == 5:
                value = struct.unpack("<f", struct.pack("<I", uf.data))[0]
            elif wire == 2:
                raw = bytes(uf.data)
                try:
                    value = _parse(raw) if raw else {}
                except (ValueError, IndexError, struct.error):
                    value = raw
            else:
                continue
            out.setdefault(uf.field_number, value)
    except Exception:
        pass
    return out


# ------------------------------------------------------------ helpers

def _get(d, *path):
    for part in path:
        if not isinstance(d, dict):
            return None
        d = d.get(part)
    return d


def _num(value, digits=None):
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return round(value, digits) if digits is not None else value


def _enum(value, prefix):
    """'POWER_STATE_DRIVE' -> 'drive'. Values the library doesn't know arrive as numbers."""
    if value is None:
        return None
    text = str(value)
    if text.startswith(prefix):
        text = text[len(prefix):]
    return text.lower()


DOOR_OPEN = {"open", "ajar", "close_error"}
SENTRY_PAUSED = {"low_soc": "low battery", "ota": "software update", "veh_occupied": "someone in the car",
                 "at_home": "at home", "at_work": "at work", "usb_full": "USB drive full", "usb_error": "USB drive error",
                 "tow_mode": "tow mode", "camera_error": "camera error", "uod": "occupant detection",
                 "creature_cmft_mode": "Keep Climate is on"}
KEEP_CLIMATE_ON = {"enabled", "pet_mode_on"}
WINDOW_CLOSED = {"fully_closed", "unknown", "unknown_de_initialized", None}
ACTIVE_SEAT = {"low", "medium", "high"}


def _seat_summary(seats):
    """{'driver': 'heat high, cool low', ...} for seats that are on."""
    out = {}
    for key, value in (seats or {}).items():
        level = _enum(value, "SEAT_CLIMATE_MODE_")
        if level in (None, "off", "unknown") or not isinstance(level, str):
            continue
        if key.startswith("driver"):
            seat = "driver"
        elif key.startswith("front_passenger"):
            seat = "passenger"
        elif key.startswith("rear_passenger"):
            seat = "rear " + key.rsplit("_", 1)[-1]
        else:
            seat = key
        kind = "cool" if "_vent_" in key else "heat"
        levels = out.setdefault(seat, {})
        levels[kind] = level
    return {seat: ", ".join(f"{k} {v}" for k, v in sorted(levels.items())) for seat, levels in out.items()}


# --------------------------------------------------------------- the snapshot

def snapshot(vehicle, now=None):
    """Plain dict of everything the app tracks, from one UserVehicleData message."""
    now = time.time() if now is None else now
    full = MessageToDict(vehicle, preserving_proto_field_name=True)
    cfg = full.get("config", {})
    st = full.get("state", {})
    bat, body, chs, chg, gps = (st.get(k, {}) for k in ("battery", "body", "chassis", "charging", "gps"))
    hvac, sentry, sw = st.get("hvac", {}), st.get("sentry_state", {}), st.get("software_update", {})
    notes = st.get("notifications", {})
    active = sentry.get("sentry_active_state", {}) or {}

    extra = unknown(vehicle.state)
    energy = extra.get(31) if isinstance(extra.get(31), dict) else {}
    gps_extra = unknown(vehicle.state.gps)

    car_ts = _num(st.get("last_updated_ms"))
    doors = {
        "front left door": _enum(body.get("front_left_door"), "DOOR_STATE_"),
        "front right door": _enum(body.get("front_right_door"), "DOOR_STATE_"),
        "rear left door": _enum(body.get("rear_left_door"), "DOOR_STATE_"),
        "rear right door": _enum(body.get("rear_right_door"), "DOOR_STATE_"),
        "frunk": _enum(body.get("front_cargo"), "DOOR_STATE_"),
        "liftgate": _enum(body.get("rear_cargo"), "DOOR_STATE_"),
    }
    windows = {
        "front left window": _enum(_get(body, "window_position", "left_front"), "WINDOW_POSITION_STATUS_"),
        "front right window": _enum(_get(body, "window_position", "right_front"), "WINDOW_POSITION_STATUS_"),
        "rear left window": _enum(_get(body, "window_position", "left_rear"), "WINDOW_POSITION_STATUS_"),
        "rear right window": _enum(_get(body, "window_position", "right_rear"), "WINDOW_POSITION_STATUS_"),
    }
    open_now = [name for name, value in doors.items() if value in DOOR_OPEN]
    open_now += [name for name, value in windows.items() if value not in WINDOW_CLOSED]
    if not any(v for v in windows.values()):
        all_windows = _enum(body.get("all_windows_position"), "ALL_WINDOW_POSITION_")
        if all_windows not in (None, "closed", "unknown"):
            open_now.append("windows")

    tires = {
        "fl": _num(chs.get("front_left_tire_pressure_bar"), 3),
        "fr": _num(chs.get("front_right_tire_pressure_bar"), 3),
        "rl": _num(chs.get("rear_left_tire_pressure_bar"), 3),
        "rr": _num(chs.get("rear_right_tire_pressure_bar"), 3),
    }
    tire_warn = [k for k in ("left_front", "right_front", "left_rear", "right_rear")
                 if _enum(chs.get(f"soft_warn_{k}"), "WARNING_") == "on"
                 or _enum(chs.get(f"hard_warn_{k}"), "WARNING_") == "on"]
    tire_sensor = [k for k in ("left_front", "right_front", "left_rear", "right_rear")
                   if _enum(chs.get(f"sensor_defective_{k}"), "TIRE_PRESSURE_SENSOR_DEFECTIVE_") == "on"]

    lat = _num(_get(gps, "location", "latitude"))
    lon = _num(_get(gps, "location", "longitude"))
    if not lat and not lon:
        lat = lon = None
    elevation = _num(gps.get("elevation"))
    gps_acc = gps_extra.get(6)

    version_available = sw.get("version_available") or ""
    if version_available in ("0.0.0", "0"):
        version_available = ""

    snap = {
        "ts": round(now, 1),
        "car_ts": round(car_ts / 1000, 1) if car_ts else None,
        "connected": _enum(st.get("cloud_connection"), "CLOUD_CONNECTION_") == "connected",

        "model": _enum(cfg.get("model"), "MODEL_"),
        "variant": _enum(cfg.get("variant"), "MODEL_VARIANT_"),
        "nickname": cfg.get("nickname") or "",

        "power": _enum(st.get("power"), "POWER_STATE_"),
        "gear": _enum(st.get("gear_position"), "GEAR_"),
        "drive_mode": _enum(st.get("drive_mode"), "DRIVE_MODE_") if str(st.get("drive_mode", "")).startswith("DRIVE_MODE_")
        else _enum(st.get("drive_mode"), "DRIVEMODE_"),
        "speed": _num(chs.get("speed"), 1) or 0.0,
        "odo": _num(chs.get("odometer_km"), 3),

        "soc": _num(bat.get("charge_percent"), 2),
        "kwh": _num(bat.get("kwhr"), 3),
        "cap_kwh": _num(bat.get("capacity_kwhr"), 2),
        "range_km": _num(bat.get("remaining_range"), 1),
        "real_range_km": _num(energy.get(2), 1) if isinstance(energy.get(2), float) else None,
        "rated_whmi": _num(energy.get(3), 1) if isinstance(energy.get(3), float) else None,
        "learned_whmi": _num(energy.get(4), 1) if isinstance(energy.get(4), float) else None,
        "batt_kw": _num(energy.get(5), 2) if isinstance(energy.get(5), float) else None,
        "health": _num(bat.get("battery_health_level"), 1),
        "cell_min": _num(bat.get("min_cell_temp"), 1),
        "cell_max": _num(bat.get("max_cell_temp"), 1),
        "precon": _enum(bat.get("preconditioning_status"), "BATTERY_PRECON_"),
        "low_charge": _enum(bat.get("low_charge_level"), "WARNING_") == "on",
        "critical_charge": _enum(bat.get("critical_charge_level"), "WARNING_") == "on",
        "battery_warning": _enum(bat.get("battery_health"), "WARNING_") == "on",
        "range_cold_km": _num(bat.get("unavailable_range"), 1),
        "inside_c": _num(_get(st, "cabin", "interior_temp"), 1),
        "outside_c": _num(_get(st, "cabin", "exterior_temp"), 1),

        "lat": lat,
        "lon": lon,
        "elev_m": round(elevation / 100, 1) if elevation is not None else None,
        "heading": _num(gps.get("heading_precise"), 1),
        "gps_acc_m": round(gps_acc / 100, 1) if isinstance(gps_acc, float) else None,

        "charge_state": _enum(chg.get("charge_state"), "CHARGE_STATE_"),
        "energy_type": _enum(chg.get("energy_type"), "ENERGY_TYPE_"),
        "charge_kw": _num(chg.get("charge_rate_kwh_precise"), 2),
        "port_kw": _num(chg.get("port_power"), 2),
        "session_kwh": _num(chg.get("charge_session_kwh"), 3),
        "session_mi": _num(chg.get("charge_session_mi"), 1),
        "minutes_left": chg.get("session_minutes_remaining"),
        "limit": _num(chg.get("charge_limit_percent"), 0),
        "amps": chg.get("energy_ac_current_limit"),
        "wh_to_limit": chg.get("charge_limit"),
        "scheduled": _enum(chg.get("scheduled_charge"), "SCHEDULED_CHARGE_STATE_"),
        "port_door": _enum(body.get("charge_port"), "DOOR_STATE_"),

        "locked": _enum(body.get("door_locks"), "LOCK_STATE_") == "locked",
        "lock_state": _enum(body.get("door_locks"), "LOCK_STATE_"),
        "doors": doors,
        "windows": windows,
        "open": open_now,
        "alarm": _enum(_get(st, "alarm", "status"), "ALARM_STATUS_"),
        "alarm_mode": _enum(_get(st, "alarm", "mode"), "ALARM_MODE_"),
        "sentry": _enum(sentry.get("enablement_state"), "SENTRY_STATE_"),
        "sentry_threat": _enum(sentry.get("threat_level"), "SENTRY_THREAT_"),
        "sentry_usb": _enum(sentry.get("usb_drive_status"), "SENTRY_USB_DRIVE_"),
        "sentry_active": bool(active.get("is_active")),
        "sentry_paused": [SENTRY_PAUSED[k[16:]] for k, v in active.items()
                          if k.startswith("inactive_reason_") and v and k[16:] in SENTRY_PAUSED],
        "occupant": _enum(body.get("unattended_occupant_detection_status"), "UNATTENDED_OCCUPANT_DETECTION_STATUS_"),
        "living": _enum(body.get("living_object_detection_status"), "LIVING_OBJECT_DETECTION_STATUS_"),
        "ride_height": _enum(body.get("ride_height_status"), "RIDE_HEIGHT_STATUS_"),
        "mirrors": [_enum(body.get(f"front_{side}_mirror_fold_state"), "MIRROR_FOLD_STATE_") for side in ("left", "right")],
        "keyfob_low": _enum(body.get("keyfob_battery_status"), "KEYFOB_BATTERY_STATUS_") == "low",

        "tires": tires,
        "tire_warn": tire_warn,
        "tire_sensor": tire_sensor,

        "sw": chs.get("software_version") or "",
        "sw_available": version_available,
        "sw_update": _enum(sw.get("update_available"), "UPDATE_") == "available" or bool(version_available),
        "sw_state": _enum(sw.get("state"), "UPDATE_"),
        "sw_percent": sw.get("percent_complete"),

        "hvac": _enum(hvac.get("power"), "HVAC_"),
        "keep_climate": _enum(hvac.get("keep_climate_status"), "KEEP_CLIMATE_STATUS_"),
        "keep_climate_mode": _enum(hvac.get("keep_climate_condition"), "KEEP_CLIMATE_CONDITION_"),
        "climate_limited": _enum(hvac.get("hvac_limited"), "HVAC_LIMITED_") == "on",
        "cabin_set_c": _num(hvac.get("front_left_set_temperature"), 1),
        "seats": _seat_summary(hvac.get("seats")),
        "wheel_heat": _enum(hvac.get("steering_heater_level"), "STEERING_WHEEL_HEATER_LEVEL_"),
        "fault": _enum(_get(st, "fault_state", "mpb_fault_status"), "MPB_FAULT_STATUS_"),
        "powertrain_message": _enum(notes.get("powertrain_message"), "POWERTRAIN_MESSAGE_"),
        "powertrain_notice": _enum(notes.get("powertrain_notify_status"), "POWERTRAIN_NOTIFY_"),
        "charge_status": _enum(notes.get("charging_general_status"), "GENERAL_CHARGE_"),
        "lights_on": [name for name, value in (("headlights", _enum(chs.get("headlights"), "LIGHT_ACTION_")),
                                               ("hazard lights", _enum(chs.get("hazard_lights"), "LIGHT_ACTION_")))
                      if value in ("on", "hazard_on", "flash")],
        "low_power": _enum(st.get("low_power_mode_status"), "LOW_POWER_MODE_STATUS_") == "active",
        "lte": _enum(_get(st, "tcu_internet", "lte_status"), "INTERNET_"),
        "wifi": _enum(_get(st, "tcu_internet", "wifi_status"), "INTERNET_"),
    }
    return snap


RIGHT_HAND = {"GB", "UK", "IE", "JP", "AU", "NZ", "HK", "SG", "MY", "TH", "ZA", "IN", "ID", "MT", "CY", "MO"}


def car_info(vehicle):
    """Static details: model, colour, wheels, charging accounts."""
    full = MessageToDict(vehicle, preserving_proto_field_name=True)
    cfg = full.get("config", {})
    accounts = []
    for acc in cfg.get("charging_accounts", []):
        accounts.append({
            "vendor": _enum(acc.get("vendor_name"), "CHARGING_VENDOR_"),
            "status": _enum(acc.get("status"), "CHARGING_ACCOUNT_STATUS_"),
            "since": int(acc.get("created_at_epoch_sec") or 0) or None,
        })
    ea = cfg.get("ea_subscription") or {}
    return {
        "vehicle_id": vehicle.vehicle_id,
        "model": _enum(cfg.get("model"), "MODEL_"),
        "variant": _enum(cfg.get("variant"), "MODEL_VARIANT_"),
        "nickname": cfg.get("nickname") or "",
        "paint": _enum(cfg.get("paint_color"), "PAINT_COLOR_"),
        "wheels": _enum(cfg.get("wheels"), "WHEELS_"),
        "look": _enum(cfg.get("look"), "LOOK_"),
        "seats": _enum(cfg.get("rear_seat_config"), "REAR_SEAT_CONFIG_"),
        "interior": _enum(cfg.get("interior"), "INTERIOR_"),
        "roof": _enum(cfg.get("roof"), "ROOF_TYPE_"),
        "edition": _enum(cfg.get("edition"), "EDITION_"),
        "features": {
            "front_heat": _enum(cfg.get("front_seats_heating"), "FRONT_SEATS_HEATING_") == "available",
            "front_cool": _enum(cfg.get("front_seats_ventilation"), "FRONT_SEATS_VENTILATION_") == "available",
            "rear_heat": _enum(cfg.get("second_row_heated_seats"), "SECOND_ROW_HEATED_SEATS_") == "available",
            "wheel_heat": _enum(cfg.get("heated_steering_wheel"), "HEATED_STEERING_WHEEL_") == "available",
        },
        "drive_side": "right" if str(cfg.get("country_code") or "").upper() in RIGHT_HAND else "left",
        "accounts": accounts,
        "ea_plan": {
            "status": _enum(ea.get("status"), "SUBSCRIPTION_STATUS_"),
            "start": int(ea.get("start_date") or 0) or None,
            "end": int(ea.get("expiration_date") or 0) or None,
        } if ea else None,
        "ea_pnc": _enum(_get(full, "state", "charging", "ea_pnc_status"), "EA_PNC_STATUS_"),
    }
