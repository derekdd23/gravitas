"""Every field of Lucid's replies, for the Car page: labelled, grouped, with units, plus a raw view.

flatten() walks the car's message through python-lucidmotors' definitions, so fields the car
didn't report are listed too, and decodes the fields the library doesn't define (shown as #N).
to_raw() turns a reply into plain JSON, unknown fields included.

The sign-in reply is never kept: it holds the session tokens.
"""

import base64
import os
import re
import struct

from google.protobuf import descriptor as D
from google.protobuf import message_factory
from google.protobuf import unknown_fields
from lucidmotors.gen import charging_service_pb2 as C
from lucidmotors.gen import login_session_pb2 as L
from lucidmotors.gen import sentry_service_pb2 as S
from lucidmotors.gen import vehicle_state_service_pb2 as V

# replies that are kept (latest of each), and their message types
CALLS = {
    "GetUserVehicles": ("Car data", L.GetUserVehiclesResponse),
    "GetOtaVersionHistory": ("Software history", V.GetOtaVersionHistoryResponse),
    "GetDocumentInfo": ("Release notes", V.GetDocumentInfoResponse),
    "GetChargingAccountInfo": ("Charging account", C.GetChargingAccountInfoResponse),
    "GetCdrs": ("Public charging records", C.GetCdrsResponse),
    "GetEvents": ("Sentry events", S.GetEventsResponse),
}
HIDDEN_ALWAYS = {"media_download_url": "(hidden: this link opens your Sentry photos without a password)",
                 "photo_url": "(hidden)"}
PERSONAL = {"vin", "latitude", "longitude", "email", "first_name", "last_name", "username", "uid", "ema_id",
            "vehicle_id", "nickname", "address", "postal_code", "auth_id", "door_plate", "primary_user_id", "id",
            "event_id", "hmi_event_id", "evse_id", "plan_id", "coordinates", "event_geo_location", "location"}

SECTIONS = ["Battery", "Charging", "Climate", "Doors and body", "Security", "Tires and lights", "Driving",
            "Software", "Connection", "Location", "Car warnings", "Car details", "Charging plans", "Towing",
            "Phone app requests", "Other"]
SECTION_RULES = [
    ("config.charging_accounts", "Charging plans"), ("config.ea_subscription", "Charging plans"),
    ("config.", "Car details"), ("vehicle_id", "Car details"), ("access_level", "Car details"),
    ("state.battery", "Battery"), ("state.#31", "Battery"), ("state.charging", "Charging"),
    ("state.body.charge_port", "Charging"), ("state.body", "Doors and body"),
    ("state.chassis.software_version", "Software"), ("state.chassis.speed", "Driving"),
    ("state.chassis.odometer", "Driving"), ("state.chassis", "Tires and lights"), ("state.hvac", "Climate"),
    ("state.cabin", "Climate"), ("state.gps", "Location"), ("state.privacy_mode", "Location"),
    ("state.sentry_state", "Security"), ("state.alarm", "Security"), ("state.software_update", "Software"),
    ("state.tcu", "Connection"), ("state.cloud_connection", "Connection"), ("state.low_power", "Connection"),
    ("state.last_updated", "Connection"), ("state.keyless", "Doors and body"), ("state.notifications", "Car warnings"),
    ("state.fault_state", "Car warnings"), ("state.mobile_app_request", "Phone app requests"),
    ("state.trailer_state", "Towing"), ("state.power", "Driving"), ("state.gear_position", "Driving"),
    ("state.drive_mode", "Driving"),
]

# path -> (label, unit, order on the Status page or None)
_F = {}


def _add(section_items):
    for order, (path, label, unit) in enumerate(section_items):
        _F[path] = (label, unit, order)


_add([("state.battery.charge_percent", "Charge", "pct"), ("state.battery.remaining_range", "Range", "km"),
      ("state.#31.#2", "Range at your driving", "km"), ("state.battery.unavailable_range", "Range held back by the cold", "km"),
      ("state.battery.kwhr", "Energy in the battery", "kwh"), ("state.battery.capacity_kwhr", "Usable capacity", "kwh"),
      ("state.battery.battery_health_level", "Battery health", "pct"), ("state.#31.#5", "Battery power now", "kw"),
      ("state.battery.min_cell_temp", "Coldest cell", "c"), ("state.battery.max_cell_temp", "Warmest cell", "c"),
      ("state.#31.#4", "Your consumption", "whmi"), ("state.#31.#3", "Rated consumption", "whmi"),
      ("state.battery.preconditioning_status", "Battery warming", None),
      ("state.battery.preconditioning_time_remaining", "Warming time left", "min"),
      ("state.battery.low_charge_level", "Low charge warning", None),
      ("state.battery.critical_charge_level", "Critical charge warning", None),
      ("state.battery.battery_health", "Battery health warning", None),
      ("state.battery.battery_pack_type", "Battery pack", None)])
_add([("state.charging.charge_state", "Charging", None), ("state.charging.energy_type", "Charger", None),
      ("state.charging.charge_rate_kwh_precise", "Charging power", "kw"), ("state.charging.port_power", "Power at the port", "kw"),
      ("state.charging.charge_rate_mph_precise", "Range added per hour", "mph"),
      ("state.charging.charge_session_kwh", "Added this session", "kwh"), ("state.charging.charge_session_mi", "Range added this session", "mi"),
      ("state.charging.session_minutes_remaining", "Time left", "min"), ("state.charging.charge_limit_percent", "Charge limit", "pct"),
      ("state.charging.charge_limit", "Energy still to add", "wh"),
      ("state.charging.active_session_ac_current_limit", "Current limit this session", "amps"),
      ("state.charging.energy_ac_current_limit", "Maximum AC current", "amps"),
      ("state.charging.scheduled_charge", "Scheduled charging", None), ("state.charging.charge_scheduled_time", "Scheduled start", None),
      ("state.charging.scheduled_charge_unavailable", "Scheduling unavailable because", None),
      ("state.body.charge_port", "Charge port door", None), ("state.charging.cable_lock", "Cable lock", None),
      ("state.charging.ea_pnc_status", "Plug & Charge", None)])
_add([("state.hvac.power", "Climate", None), ("state.cabin.interior_temp", "Inside", "c"),
      ("state.cabin.exterior_temp", "Outside", "c"), ("state.hvac.front_left_set_temperature", "Set to", "c"),
      ("state.hvac.keep_climate_status", "Keep Climate", None), ("state.hvac.keep_climate_condition", "Keep Climate mode", None),
      ("state.hvac.hvac_limited", "Climate limited", None), ("state.hvac.precondition_status", "Cabin preconditioning", None),
      ("state.hvac.defrost", "Defrost", None), ("state.hvac.max_ac_status", "Max A/C", None),
      ("state.hvac.steering_heater", "Steering wheel heat", None), ("state.hvac.steering_heater_level", "Steering wheel heat level", None),
      ("state.hvac.rear_window_heating_status", "Rear window heat", None), ("state.hvac.sync_set", "Climate sync", None)])
_add([("state.body.door_locks", "Locks", None), ("state.body.front_left_door", "Front left door", None),
      ("state.body.front_right_door", "Front right door", None), ("state.body.rear_left_door", "Rear left door", None),
      ("state.body.rear_right_door", "Rear right door", None), ("state.body.front_cargo", "Frunk", None),
      ("state.body.rear_cargo", "Liftgate", None), ("state.body.window_position.left_front", "Front left window", None),
      ("state.body.window_position.right_front", "Front right window", None),
      ("state.body.window_position.left_rear", "Rear left window", None),
      ("state.body.window_position.right_rear", "Rear right window", None), ("state.body.all_windows_position", "All windows", None),
      ("state.body.ride_height_status", "Ride height", None), ("state.body.air_suspension_level_status", "Air suspension", None),
      ("state.body.front_left_mirror_fold_state", "Left mirror", None),
      ("state.body.front_right_mirror_fold_state", "Right mirror", None), ("state.body.walkaway_lock", "Walk-away lock", None),
      ("state.body.unattended_occupant_detection_status", "Someone left inside", None),
      ("state.body.living_object_detection_status", "Pet or child detection", None),
      ("state.body.keyfob_battery_status", "Key fob battery", None), ("state.body.access_type_status", "Last opened with", None),
      ("state.keyless_driving", "Keyless driving", None)])
_add([("state.alarm.status", "Alarm", None), ("state.alarm.mode", "Alarm mode", None),
      ("state.sentry_state.enablement_state", "Sentry", None), ("state.sentry_state.sentry_active_state.is_active", "Sentry recording", None),
      ("state.sentry_state.threat_level", "Sentry threat level", None), ("state.sentry_state.usb_drive_status", "Sentry USB drive", None),
      ("state.sentry_state.range_cost_per_day", "Range Sentry uses per day", None),
      ("state.sentry_state.enhanced_deterrence_state", "Enhanced deterrence", None),
      ("state.sentry_state.remote_alarm_state", "Remote alarm", None)])
_add([("state.chassis.front_left_tire_pressure_bar", "Front left tire", "bar"),
      ("state.chassis.front_right_tire_pressure_bar", "Front right tire", "bar"),
      ("state.chassis.rear_left_tire_pressure_bar", "Rear left tire", "bar"),
      ("state.chassis.rear_right_tire_pressure_bar", "Rear right tire", "bar"),
      ("state.chassis.tire_pressure_last_updated", "Pressures measured", "time"),
      ("state.chassis.headlights", "Headlights", None), ("state.chassis.hazard_lights", "Hazard lights", None)])
_add([("state.power", "Power", None), ("state.gear_position", "Gear", None), ("state.drive_mode", "Drive mode", None),
      ("state.chassis.speed", "Speed", "kmh"), ("state.chassis.odometer_km", "Odometer", "km")])
_add([("state.chassis.software_version", "Installed version", None),
      ("state.software_update.version_available", "Available version", None),
      ("state.software_update.update_available", "Update available", None), ("state.software_update.state", "Update", None),
      ("state.software_update.percent_complete", "Progress", "pct"),
      ("state.software_update.download_status", "Download", None),
      ("state.software_update.download_interface", "Downloading over", None),
      ("state.software_update.tcu_download_status", "Modem download", None),
      ("state.software_update.scheduled_start_time_sec", "Install scheduled", "time"),
      ("state.software_update.install_duration_minutes", "Install takes", "min")])
_add([("state.cloud_connection", "Connected to Lucid", None), ("state.last_updated_ms", "Car last reported", "time"),
      ("state.tcu_internet.lte_status", "Mobile data", None), ("state.tcu_internet.lte_type", "Mobile network", None),
      ("state.tcu_internet.lte_rssi", "Mobile signal (modem scale, 31 is best)", "plain"), ("state.tcu_internet.wifi_status", "Wi-Fi", None),
      ("state.tcu_internet.wifi_rssi", "Wi-Fi signal", "dbm"), ("state.tcu", "Modem", None),
      ("state.low_power_mode_status", "Low power mode", None)])
_add([("state.gps.location.latitude", "Latitude", "deg"), ("state.gps.location.longitude", "Longitude", "deg"),
      ("state.gps.elevation", "Elevation", "cm"), ("state.gps.heading_precise", "Heading", "deg"),
      ("state.gps.#6", "GPS accuracy", "cm"), ("state.gps.position_time", "Position taken", "time"),
      ("state.privacy_mode", "Privacy mode", None)])
_add([("state.fault_state.mpb_fault_status", "Powertrain fault", None),
      ("state.notifications.powertrain_message", "Powertrain message", None),
      ("state.notifications.powertrain_notify_status", "Powertrain notice", None),
      ("state.notifications.charging_general_status", "Charging status", None),
      ("state.notifications.battery_charge_status", "Battery charge status", None)])
_add([("config.model", "Model", None), ("config.variant", "Variant", None), ("config.edition", "Edition", None),
      ("config.nickname", "Nickname", None), ("config.paint_color", "Paint", None), ("config.interior", "Interior", None),
      ("config.wheels", "Wheels", None), ("config.look", "Look", None), ("config.roof", "Roof", None),
      ("config.battery", "Battery", None), ("config.rear_seat_config", "Rear seats", None), ("config.vin", "VIN", None),
      ("access_level", "Your access", None)])
_add([("config.ea_subscription.name", "Electrify America plan", None),
      ("config.ea_subscription.status", "Plan status", None), ("config.ea_subscription.start_date", "Plan started", "time"),
      ("config.ea_subscription.expiration_date", "Plan ends", "time")])

# a few fields outside the Status page that still deserve plain labels
LABELS = {
    "state.#31.#1": "Unknown (next to the decoded range fields)",
    **{f"state.chassis.{kind}_{side}_{end}": f"{what}, {end} {side}"
       for kind, what in (("soft_warn", "Low tire warning"), ("hard_warn", "Very low tire warning"),
                          ("sensor_defective", "Tire sensor fault"))
       for side in ("left", "right") for end in ("front", "rear")},
    "config.charging_accounts[].created_at_epoch_sec": "Account opened",
    "config.charging_accounts[].expiry_on_epoch_sec": "Account expires",
}


ACRONYMS = {"ac": "AC", "dc": "DC", "lte": "LTE", "usb": "USB", "ota": "OTA", "hvac": "HVAC", "gps": "GPS", "ea": "EA",
            "pnc": "Plug & Charge", "wifi": "Wi-Fi", "soc": "SoC", "mpb": "MPB", "id": "ID", "vin": "VIN", "ev": "EV",
            "bmu": "BMU", "tcu": "modem", "uod": "occupant detection", "rssi": "signal", "ccs": "CCS", "nacs": "NACS",
            "ui": "UI", "rwd": "RWD", "awd": "AWD", "3g": "3G", "4g": "4G", "5g": "5G"}


def _humanize(name):
    words = [ACRONYMS.get(w.lower(), w) for w in name.replace("_", " ").split()]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


_ENUM_PREFIX = {}


def _enum_text(enum_type, number):
    if enum_type.full_name not in _ENUM_PREFIX:
        names = [v.name for v in enum_type.values]
        own = re.sub(r"(?<!^)(?=[A-Z])", "_", enum_type.name).upper() + "_"     # DriveMode -> DRIVE_MODE_
        if all(n.startswith(own) for n in names):
            prefix = own
        else:
            prefix = os.path.commonprefix(names) if len(names) > 1 else ""
            prefix = prefix[:prefix.rfind("_") + 1] if "_" in prefix else ""
        _ENUM_PREFIX[enum_type.full_name] = prefix
    value = enum_type.values_by_number.get(number)
    if value is None:
        return f"Unnamed value {number}"
    prefix = _ENUM_PREFIX[enum_type.full_name]
    own = re.sub(r"(?<!^)(?=[A-Z])", "_", enum_type.name).upper() + "_"
    name = value.name[len(prefix):] if value.name.startswith(prefix) else value.name
    if name.startswith(own):
        name = name[len(own):]
    return _humanize((name or value.name).lower())


def _unit_guess(path, kind):
    name = path.rsplit(".", 1)[-1]
    if kind not in ("number",):
        return None
    if name.endswith("_km") or name.endswith("_range"):
        return "km"
    if name.endswith("_bar"):
        return "bar"
    if "temp" in name:
        return "c"
    if name.endswith("_percent"):
        return "pct"
    if name.endswith("_ms") or name.endswith("_epoch_sec") or name.endswith("_time_sec") or name.endswith("_date"):
        return "time"
    if "rssi" in name:
        return "dbm"
    if name.endswith("_minutes") or name.endswith("minutes_remaining"):
        return "min"
    return None


def _section(path):
    for prefix, section in SECTION_RULES:
        if path.startswith(prefix):
            return section
    return "Other"


def _is_personal(path):
    parts = re.split(r"[.\[\]]+", path)
    return any(p in PERSONAL for p in parts if p)


def _entry(path, value, kind, reported, unknown=False, text=None):
    base = re.sub(r"\[\d+\]", "[]", path)
    label, unit, order = _F.get(base, (None, None, None))
    if label is None:
        label = LABELS.get(base) or (f"Unknown field {path.rsplit('.', 1)[-1]}" if unknown else
                                     _humanize(base.rsplit(".", 1)[-1].replace("[]", "")))
    if unit is None:
        unit = _unit_guess(base, kind)
    if reported and kind == "number" and value in (65535, 4294967295, 18446744073709551615):
        reported = False                                  # Lucid's "no value" placeholder
    if reported and kind == "text" and value in ("0.0.0", "0"):
        reported = False
    if text and kind == "enum":
        low, lab = text.lower(), label.lower()
        if low.startswith(lab + " ") and len(text) > len(label) + 1:          # "Sentry USB drive connected"
            text = text[len(label) + 1:]
        elif re.match(r"^(state|status) \S", low):                           # "State idle"
            text = text.split(" ", 1)[1]
        text = text[:1].upper() + text[1:]
    return {"path": path, "section": _section(base), "label": label, "value": value, "text": text, "kind": kind,
            "unit": unit, "reported": reported, "unknown": unknown, "decoded": unknown and base in _F,
            "featured": order, "personal": _is_personal(path)}


# ------------------------------------------------------------------ unknown fields
def _varint(data, i):
    shift = result = 0
    while True:
        if i >= len(data):
            raise ValueError("truncated")
        byte = data[i]
        i += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, i
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def _printable(raw):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text if all(ch.isprintable() or ch in "\t\n\r" for ch in text) else None


def _raw_fields(raw):
    out, i = [], 0
    while i < len(raw):
        key, i = _varint(raw, i)
        number, wire = key >> 3, key & 7
        if number == 0:
            raise ValueError("field 0")
        if wire == 0:
            value, i = _varint(raw, i)
        elif wire == 1:
            value = struct.unpack("<d", raw[i:i + 8])[0]
            i += 8
        elif wire == 5:
            value = struct.unpack("<f", raw[i:i + 4])[0]
            i += 4
        elif wire == 2:
            length, i = _varint(raw, i)
            value = bytes(raw[i:i + length])
            i += length
        else:
            raise ValueError("wire type")
        if i > len(raw):
            raise ValueError("truncated")
        out.append((number, wire, value))
    return out


def _decode_len(raw):
    """Length-delimited bytes -> ("message", fields) | ("text", str) | ("bytes", hex)."""
    text = _printable(raw) if raw else ""
    if text is not None:
        return "text", text
    try:
        return "message", _raw_fields(raw)
    except (ValueError, IndexError, struct.error):
        return "bytes", raw.hex()


def _unknown_list(msg):
    try:
        found = list(unknown_fields.UnknownFieldSet(msg))
    except Exception:
        return []
    out = []
    for uf in found:
        if uf.wire_type == 0:
            out.append((uf.field_number, 0, uf.data))
        elif uf.wire_type == 1:
            out.append((uf.field_number, 1, struct.unpack("<d", struct.pack("<Q", uf.data))[0]))
        elif uf.wire_type == 5:
            out.append((uf.field_number, 5, struct.unpack("<f", struct.pack("<I", uf.data))[0]))
        elif uf.wire_type == 2:
            out.append((uf.field_number, 2, bytes(uf.data)))
    return out


def _round(value):
    return round(value, 6) if isinstance(value, float) else value


def _flatten_unknown(fields, prefix, out):
    for number, wire, value in fields:
        path = f"{prefix}#{number}"
        if wire == 2:
            kind, decoded = _decode_len(value)
            if kind == "message":
                _flatten_unknown(decoded, path + ".", out)
                continue
            out.append(_entry(path, decoded, "text", True, unknown=True))
        else:
            out.append(_entry(path, _round(value), "number", True, unknown=True))


# ------------------------------------------------------------------ flatten
def _repeated(fd):
    value = getattr(fd, "is_repeated", None)
    return value if value is not None else fd.label == D.FieldDescriptor.LABEL_REPEATED


def _flatten(msg, prefix, out, depth=0):
    if depth > 8:
        return
    for fd in msg.DESCRIPTOR.fields:
        path = prefix + fd.name
        repeated = _repeated(fd)
        value = getattr(msg, fd.name)
        if fd.message_type is not None and fd.message_type.GetOptions().map_entry:
            items = dict(value)
            if not items:
                out.append(_entry(path, None, "text", False))
            for key, item in items.items():
                if hasattr(item, "DESCRIPTOR"):
                    _flatten(item, f"{path}.{key}.", out, depth + 1)
                else:
                    out.append(_entry(f"{path}.{key}", _round(item), "number" if isinstance(item, (int, float)) else "text", True))
            continue
        if fd.type == D.FieldDescriptor.TYPE_MESSAGE:
            if fd.message_type.full_name == "google.protobuf.Timestamp":
                items = list(value) if repeated else [value]
                for i, ts in enumerate(items):
                    p = f"{path}[{i}]" if repeated else path
                    out.append(_entry(p, ts.seconds or None, "number", bool(ts.seconds)))
                    out[-1]["unit"] = "time"
                continue
            if repeated:
                if len(value) == 0:
                    start = len(out)
                    _flatten(message_factory.GetMessageClass(fd.message_type)(), path + "[].", out, depth + 1)
                    for e in out[start:]:
                        e["reported"] = False
                for i, item in enumerate(value):
                    _flatten(item, f"{path}[{i}].", out, depth + 1)
                continue
            start = len(out)
            present = msg.HasField(fd.name)
            _flatten(value, path + ".", out, depth + 1)
            if not present:
                for e in out[start:]:
                    e["reported"] = False
            continue
        if repeated:
            items = list(value)
            if fd.enum_type is not None:
                text = ", ".join(_enum_text(fd.enum_type, v) for v in items)
                out.append(_entry(path, [int(v) for v in items], "enum", bool(items), text=text or None))
            else:
                out.append(_entry(path, [_round(v) for v in items], "text", bool(items),
                                  text=", ".join(str(v) for v in items) or None))
            continue
        has_presence = getattr(fd, "has_presence", False)
        if fd.enum_type is not None:
            number = int(value)
            reported = msg.HasField(fd.name) if has_presence else number != 0
            out.append(_entry(path, number, "enum", reported, text=_enum_text(fd.enum_type, number)))
        elif fd.type == D.FieldDescriptor.TYPE_BOOL:
            reported = msg.HasField(fd.name) if has_presence else bool(value)
            out.append(_entry(path, bool(value), "bool", reported))
        elif fd.type in (D.FieldDescriptor.TYPE_STRING,):
            out.append(_entry(path, value, "text", msg.HasField(fd.name) if has_presence else value != ""))
        elif fd.type == D.FieldDescriptor.TYPE_BYTES:
            out.append(_entry(path, value.hex(), "text", bool(value)))
        else:
            reported = msg.HasField(fd.name) if has_presence else value != 0
            out.append(_entry(path, _round(value), "number", reported))
    _flatten_unknown(_unknown_list(msg), prefix, out)


def flatten(car):
    """Every field of one car (a UserVehicleData message), in Status-page order within each section."""
    out = []
    _flatten(car, "", out)
    rank = {s: i for i, s in enumerate(SECTIONS)}
    out.sort(key=lambda e: (rank.get(e["section"], 99), e["featured"] if e["featured"] is not None else 999, e["path"]))
    return out


# ------------------------------------------------------------------ raw JSON
def _raw_unknown(fields):
    out = {}
    for number, wire, value in fields:
        key = f"#{number}"
        if wire == 2:
            kind, decoded = _decode_len(value)
            value = _raw_unknown(decoded) if kind == "message" else decoded
        else:
            value = _round(value)
        if key in out:
            out[key] = out[key] if isinstance(out[key], list) else [out[key]]
            out[key].append(value)
        else:
            out[key] = value
    return out


def to_raw(msg):
    """A reply as plain JSON: field names, enum names, unknown fields as "#N". Sentry photo links are hidden."""
    out = {}
    for fd, value in msg.ListFields():
        if fd.name in HIDDEN_ALWAYS:
            out[fd.name] = HIDDEN_ALWAYS[fd.name]
            continue
        repeated = _repeated(fd)
        if fd.message_type is not None and fd.message_type.GetOptions().map_entry:
            out[fd.name] = {str(k): (to_raw(v) if hasattr(v, "DESCRIPTOR") else _round(v)) for k, v in value.items()}
        elif fd.type == D.FieldDescriptor.TYPE_MESSAGE:
            out[fd.name] = [to_raw(v) for v in value] if repeated else to_raw(value)
        elif fd.enum_type is not None:
            names = lambda v: (fd.enum_type.values_by_number[v].name if v in fd.enum_type.values_by_number else int(v))
            out[fd.name] = [names(v) for v in value] if repeated else names(value)
        elif fd.type == D.FieldDescriptor.TYPE_BYTES:
            out[fd.name] = base64.b64encode(value).decode()
        else:
            out[fd.name] = [_round(v) for v in value] if repeated else _round(value)
    out.update(_raw_unknown(_unknown_list(msg)))
    return out


def parse(call, item):
    """A kept reply ({"ts", "b64"}) back into its message, or None."""
    if not item or call not in CALLS:
        return None
    try:
        return CALLS[call][1].FromString(base64.b64decode(item["b64"]))
    except Exception:
        return None


def keep(reply):
    """What to keep of a reply: its bytes (unknown fields included)."""
    return base64.b64encode(reply.SerializeToString()).decode()
