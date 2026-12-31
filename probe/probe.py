#!/usr/bin/env python3
"""
Gravity probe: a one-time, read-only look at everything Lucid's app API
returns for your account and car.

What it does
  * Logs in with LUCID_USERNAME and LUCID_PASSWORD from the environment.
  * Makes read-only calls only. It never wakes the car, and never unlocks,
    opens, starts, stops or changes anything.
  * Records every field the car sends, including fields the library's
    definitions don't know about yet ("unknown fields"). That is where new
    Gravity data shows up.
  * Optionally keeps taking snapshots for a few hours (WATCH_HOURS), so we can
    see which values move while you drive or charge.

Where results go (one folder per run, under /output)
  share/summary.txt     readable overview, personal details blanked
  share/report.json     every response, personal details blanked
  share/watch-*         snapshots over time, if WATCH_HOURS is set
  private/              unredacted responses, raw bytes and Sentry photos.
                        Keep these on the NAS. Don't share them.

Settings (environment variables)
  LUCID_USERNAME, LUCID_PASSWORD   required
  LUCID_REGION         us (default), eu, sa or me
  WATCH_HOURS          0 (default) = one snapshot. 3 = keep watching 3 hours
  WATCH_EVERY_MINUTES  3 (default), never less than 1
  SENTRY_DAYS          90 (default): how far back to list Sentry events
  DOWNLOAD_PHOTOS      true (default): save Sentry photos under private/
"""

import asyncio
import json
import os
import struct
import sys
import time
import traceback
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import grpc
from google.protobuf import empty_pb2, unknown_fields
from google.protobuf.json_format import MessageToDict
from google.protobuf.message import Message

import lucidmotors
from lucidmotors import LucidAPI, NotificationChannelType, Region
from lucidmotors.gen import (
    charging_service_pb2,
    login_session_pb2,
    salesforce_service_pb2,
    sentry_service_pb2,
    subscription_service_pb2,
    subscription_service_pb2_grpc,
    user_preferences_service_pb2,
    user_preferences_service_pb2_grpc,
    user_profile_service_pb2,
    vehicle_state_service_pb2,
)

# --------------------------------------------------------------- settings

USERNAME = os.environ.get("LUCID_USERNAME", "").strip()
PASSWORD = os.environ.get("LUCID_PASSWORD", "")
REGION = Region((os.environ.get("LUCID_REGION", "us") or "us").strip().lower())
OUT_ROOT = Path(os.environ.get("OUTPUT_DIR", "/output"))
WATCH_HOURS = float(os.environ.get("WATCH_HOURS", "0") or 0)
WATCH_EVERY_MINUTES = max(1.0, float(os.environ.get("WATCH_EVERY_MINUTES", "3") or 3))
SENTRY_DAYS = int(os.environ.get("SENTRY_DAYS", "90") or 90)
DOWNLOAD_PHOTOS = (os.environ.get("DOWNLOAD_PHOTOS", "true") or "").strip().lower() in ("1", "true", "yes")

RUN_STAMP = datetime.now().strftime("%Y-%m-%d_%H%M%S")
RUN_DIR = OUT_ROOT / RUN_STAMP
SHARE = RUN_DIR / "share"
PRIVATE = RUN_DIR / "private"

# Never written anywhere, not even under private/.
SECRET_KEYS = {"session_info", "encryption", "id_token", "refresh_token", "gigya_jwt", "password"}

# Blanked in everything under share/.
SENSITIVE_KEYS = {
    "vin", "ema_id", "nickname", "email", "username", "first_name", "last_name", "preferred_name",
    "phones", "phone", "number", "address", "street", "city", "postal_code",
    "latitude", "longitude", "home_address", "work_address", "mac_address",
    "device_id", "deviceId", "door_plate", "user_id", "primary_user_id", "uid",
    "vehicle_id", "auth_id", "media_download_url", "photo_url", "technician_name",
    "advisor_name", "work_order_number", "service_appt_id", "service_appt_number",
    "lucid_id", "customer_id", "face_id", "pin", "referral_code",
    "notification_device_token", "bluetooth_saved_devices", "mobile_key_pairing",
    "key_fob_linking", "physical_reference", "directions", "referrals",
}

PERSONAL_STRINGS = set()   # filled in after login: VIN, email, names, account ids
CAR_POSITION = []          # latitude and longitude values seen, to catch them in unknown fields

RESULTS = []               # one entry per call, for summary.txt
REPORT = {}                # share/report.json
NOTES = []                 # extra lines for summary.txt


def now_utc():
    return datetime.now(timezone.utc)


def log(text):
    print(text, flush=True)


def remember_personal(*values):
    for value in values:
        if isinstance(value, str) and len(value.strip()) >= 4:
            PERSONAL_STRINGS.add(value.strip())


def remember_position(lat, lon):
    for value in (lat, lon):
        if isinstance(value, (int, float)) and value:
            CAR_POSITION.append(float(value))


def near_car_position(value):
    return any(abs(value - p) < 0.05 for p in CAR_POSITION)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def enum_name(msg, field, value=None):
    """Name of an enum value, or the bare number if the library doesn't know it."""
    fd = msg.DESCRIPTOR.fields_by_name[field]
    number = getattr(msg, field) if value is None else value
    known = fd.enum_type.values_by_number.get(number)
    return known.name if known else str(number)


# ------------------------------------------------------------- redaction

def strip_secrets(obj):
    if isinstance(obj, dict):
        return {k: strip_secrets(v) for k, v in obj.items() if k not in SECRET_KEYS}
    if isinstance(obj, list):
        return [strip_secrets(v) for v in obj]
    return obj


def is_blank(value):
    return value in (None, "", [], {}, 0, 0.0, False, "0")


def redact(obj, key=None):
    if isinstance(obj, dict):
        if key in SENSITIVE_KEYS and obj:
            return "[blanked]"
        return {k: redact(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        if key in SENSITIVE_KEYS and obj:
            return f"[blanked: {len(obj)} items]"
        return [redact(v, key) for v in obj]
    if key in SENSITIVE_KEYS and not is_blank(obj):
        return "[blanked]"
    if isinstance(obj, str) and any(p in obj for p in PERSONAL_STRINGS):
        return "[blanked]"
    return obj


def redact_text(text):
    for p in PERSONAL_STRINGS:
        text = text.replace(p, "[blanked]")
    return text


# -------------------------------------------- fields the library doesn't know

def read_varint(data, i):
    shift = 0
    result = 0
    while True:
        if i >= len(data):
            raise ValueError("truncated varint")
        byte = data[i]
        i += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, i
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def looks_like_text(data):
    if not data:
        return False
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return all(ch.isprintable() or ch in "\r\n\t" for ch in text)


def decode_scalar(wire_type, value):
    if wire_type == 0:
        out = {"varint": value}
        if value >= 2 ** 63:
            out["as_signed"] = value - 2 ** 64
        return out
    if wire_type == 1:
        return {"fixed64": value, "as_double": struct.unpack("<d", struct.pack("<Q", value))[0]}
    if wire_type == 5:
        return {"fixed32": value, "as_float": struct.unpack("<f", struct.pack("<I", value))[0]}
    return {"value": value}


def raw_parse(data, depth):
    fields = []
    i = 0
    while i < len(data):
        key, i = read_varint(data, i)
        number, wire_type = key >> 3, key & 7
        if number == 0:
            raise ValueError("field number 0")
        if wire_type == 0:
            value, i = read_varint(data, i)
            decoded = decode_scalar(0, value)
        elif wire_type == 1:
            if i + 8 > len(data):
                raise ValueError("truncated fixed64")
            decoded = decode_scalar(1, int.from_bytes(data[i:i + 8], "little"))
            i += 8
        elif wire_type == 5:
            if i + 4 > len(data):
                raise ValueError("truncated fixed32")
            decoded = decode_scalar(5, int.from_bytes(data[i:i + 4], "little"))
            i += 4
        elif wire_type == 2:
            length, i = read_varint(data, i)
            if i + length > len(data):
                raise ValueError("truncated bytes")
            decoded = decode_bytes(data[i:i + length], depth + 1)
            i += length
        else:
            raise ValueError("unsupported wire type")
        fields.append({"field_number": number, "wire_type": wire_type, "value": decoded})
    return fields


def decode_bytes(data, depth=0):
    if looks_like_text(data):
        return {"text": data.decode("utf-8")}
    if depth < 8 and data:
        try:
            return {"message": raw_parse(data, depth)}
        except ValueError:
            pass
    return {"bytes": len(data), "hex": data[:64].hex()}


def unknown_field_list(field_set, depth=0):
    out = []
    for uf in field_set:
        if uf.wire_type == 2:
            value = decode_bytes(bytes(uf.data), depth)
        elif uf.wire_type == 3:
            value = {"message": unknown_field_list(uf.data, depth + 1)}
        else:
            value = decode_scalar(uf.wire_type, uf.data)
        out.append({"field_number": uf.field_number, "wire_type": uf.wire_type, "value": value})
    return out


def unknown_tree(msg):
    """Unknown fields anywhere inside msg, keyed by where they sit."""
    tree = {}
    try:
        found = unknown_field_list(unknown_fields.UnknownFieldSet(msg))
    except Exception:
        found = []
    if found:
        tree["_unknown"] = found
    for fd, value in msg.ListFields():
        if fd.message_type is None or fd.message_type.GetOptions().map_entry:
            continue
        items = list(value) if fd.is_repeated else [value]
        for index, sub in enumerate(items):
            if isinstance(sub, Message):
                sub_tree = unknown_tree(sub)
                if sub_tree:
                    tree[f"{fd.name}[{index}]" if fd.is_repeated else fd.name] = sub_tree
    return tree


def redact_unknown(node):
    if isinstance(node, list):
        return [redact_unknown(v) for v in node]
    if not isinstance(node, dict):
        return node
    position = any(isinstance(node.get(k), float) and near_car_position(node[k]) for k in ("as_double", "as_float"))
    out = {}
    for key, value in node.items():
        if key == "text":
            out[key] = f"[blanked: {len(value)} characters]"
        elif position and key in ("as_double", "as_float", "fixed64", "fixed32"):
            out[key] = "[blanked]"
        else:
            out[key] = redact_unknown(value)
    return out


def describe_unknown(value):
    if "message" in value:
        return "(nested)"
    if "text" in value:
        return f'"{value["text"]}"' if not value["text"].startswith("[blanked") else value["text"]
    if "varint" in value:
        extra = f" (signed {value['as_signed']})" if "as_signed" in value else ""
        return f"{value['varint']}{extra}"
    if "fixed64" in value or "fixed32" in value:
        dec = value.get("as_double", value.get("as_float"))
        whole = value.get("fixed64", value.get("fixed32"))
        if isinstance(dec, str):
            return dec
        return f"{dec:.6g} as a decimal, {whole} as a whole number"
    if "bytes" in value:
        return f"<{value['bytes']} bytes>"
    return json.dumps(value)


def raw_unknown_value(value):
    for key in ("varint", "as_double", "as_float", "text", "hex"):
        if key in value:
            return value[key]
    return json.dumps(value, sort_keys=True)


def flatten_unknown(tree, prefix="", raw=False):
    rows = []
    for key, value in tree.items():
        if key == "_unknown":
            for field in value:
                rows += flatten_unknown_field(field, f"{prefix}#{field['field_number']}", raw)
        else:
            rows += flatten_unknown(value, f"{prefix}.{key}" if prefix else key, raw)
    return rows


def flatten_unknown_field(field, path, raw):
    value = field["value"]
    if "message" in value:
        rows = []
        for sub in value["message"]:
            rows += flatten_unknown_field(sub, f"{path}#{sub['field_number']}", raw)
        return rows or [(path, "(empty)")]
    return [(path, raw_unknown_value(value) if raw else describe_unknown(value))]


# ------------------------------------------------------------- recording

def flatten(obj, prefix="", out=None, list_cap=3):
    if out is None:
        out = []
    if isinstance(obj, dict):
        if not obj and prefix:
            out.append((prefix, {}))
        for key, value in obj.items():
            flatten(value, f"{prefix}.{key}" if prefix else key, out, list_cap)
    elif isinstance(obj, list):
        if not obj:
            out.append((prefix, []))
        for index, value in enumerate(obj[:list_cap]):
            flatten(value, f"{prefix}[{index}]", out, list_cap)
        if len(obj) > list_cap:
            out.append((f"{prefix}[...]", f"{len(obj) - list_cap} more"))
    else:
        out.append((prefix, obj))
    return out


def not_sent(msg, prefix=""):
    """Sections defined in the library that this response left out entirely."""
    rows = []
    for fd in msg.DESCRIPTOR.fields:
        if fd.message_type is None or fd.message_type.GetOptions().map_entry:
            continue
        path = f"{prefix}.{fd.name}" if prefix else fd.name
        if fd.is_repeated:
            items = getattr(msg, fd.name)
            if len(items):
                rows += not_sent(items[0], f"{path}[0]")
            continue
        if not msg.HasField(fd.name):
            rows.append(path)
        elif not fd.message_type.full_name.startswith("google.protobuf."):
            rows += not_sent(getattr(msg, fd.name), path)
    return rows


def scrubbed(resp):
    """A copy with login tokens removed, so raw bytes never hold them."""
    copy = type(resp)()
    copy.CopyFrom(resp)
    _scrub(copy)
    return copy


def _scrub(msg):
    for fd, value in list(msg.ListFields()):
        if fd.name in SECRET_KEYS:
            msg.ClearField(fd.name)
        elif fd.message_type is not None and not fd.message_type.GetOptions().map_entry:
            for sub in (value if fd.is_repeated else [value]):
                if isinstance(sub, Message):
                    _scrub(sub)


def record(name, resp):
    safe = name.replace(" ", "_").replace("/", "-")
    (PRIVATE / "raw").mkdir(parents=True, exist_ok=True)
    (PRIVATE / "raw" / f"{safe}.bin").write_bytes(scrubbed(resp).SerializeToString())
    full = strip_secrets(MessageToDict(resp, preserving_proto_field_name=True,
                                       always_print_fields_with_no_presence=True))
    filled = strip_secrets(MessageToDict(resp, preserving_proto_field_name=True))
    unknown = unknown_tree(resp)
    write_json(PRIVATE / "json" / f"{safe}.json", {"response": full, "unknown_fields": unknown})
    REPORT[name] = {"ok": True, "response": redact(full), "unknown_fields": redact_unknown(unknown)}
    filled_paths = {path for path, _ in flatten(filled, list_cap=1000)}
    RESULTS.append({
        "name": name,
        "ok": True,
        "filled": flatten(redact(filled)),
        "empty": [path for path, _ in flatten(full) if path not in filled_paths],
        "not_sent": [p for p in not_sent(resp) if p.split(".")[-1] not in SECRET_KEYS],
        "unknown": flatten_unknown(redact_unknown(unknown)),
    })


def record_error(name, exc):
    if isinstance(exc, grpc.aio.AioRpcError):
        text = f"{exc.code().name}: {exc.details()}"
    else:
        text = f"{type(exc).__name__}: {exc}"
    text = redact_text(text)
    RESULTS.append({"name": name, "ok": False, "error": text})
    REPORT[name] = {"ok": False, "error": text}
    return text


async def probe(name, make_call):
    try:
        resp = await make_call()
    except Exception as exc:  # one failed call never stops the others
        log(f"  {name}: failed ({record_error(name, exc)})")
        return None
    record(name, resp)
    log(f"  {name}: ok")
    return resp


# ------------------------------------------------------------- summary

def show(value):
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text if len(text) <= 140 else text[:137] + "..."


def write_summary(vehicles):
    lines = [
        "Gravity probe summary",
        f"Run: {RUN_STAMP}",
        f"Library: python-lucidmotors {lucidmotors.__version__}, region {REGION.value}",
    ]
    for index, v in enumerate(vehicles):
        lines.append(f"Car {index + 1}: {enum_name(v.config, 'model')}, {enum_name(v.config, 'variant')}, "
                     f"software {v.state.chassis.software_version or 'unknown'}")
    lines += [
        "Personal details (VIN, names, email, phone, addresses, GPS, account ids) are blanked here.",
        "A number where a name is expected means a value the library doesn't know yet.",
        "",
        "== Calls ==",
    ]
    for r in RESULTS:
        if r["ok"]:
            lines.append(f"OK    {r['name']:<52} {len(r['filled'])} filled, {len(r['empty'])} empty or zero, "
                         f"{len(r['not_sent'])} sections not sent, {len(r['unknown'])} unknown")
        else:
            lines.append(f"FAIL  {r['name']:<52} {r['error']}")
    if NOTES:
        lines += ["", "== Notes =="] + NOTES
    for r in RESULTS:
        if not r["ok"]:
            continue
        lines += ["", "=" * 78, r["name"], "=" * 78]
        if r["unknown"]:
            lines.append("-- Unknown fields (not in the library's definitions) --")
            lines += [f"  {path} = {value}" for path, value in r["unknown"]]
        lines.append("-- Filled --")
        lines += [f"  {path} = {show(value)}" for path, value in r["filled"]] or ["  (nothing)"]
        if r["empty"]:
            lines.append("-- Empty or zero --")
            lines += [f"  {path}" for path in r["empty"]]
        if r["not_sent"]:
            lines.append("-- Sections not sent --")
            lines += [f"  {path}" for path in r["not_sent"]]
    SHARE.mkdir(parents=True, exist_ok=True)
    (SHARE / "summary.txt").write_text("\n".join(lines) + "\n")
    write_json(SHARE / "report.json", REPORT)


# ------------------------------------------------------------- the calls

def stable_device_id():
    path = OUT_ROOT / "device-id.txt"
    if path.exists():
        return path.read_text().strip()
    device_id = uuid.uuid4().hex[:12]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(device_id)
    return device_id


def download(url, dest):
    request = urllib.request.Request(url, headers={"User-Agent": "gravitas-probe"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        data = reply.read()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return len(data)


async def account_calls(api, login, subs, prefs):
    log("Account")
    await probe("GetUserVehicles", lambda: api._login_service.GetUserVehicles(
        login_session_pb2.GetUserVehiclesRequest()))
    await probe("GetSubscription (app notification topics)", lambda: api._login_service.GetSubscription(
        login_session_pb2.GetSubscriptionRequest()))
    profile = await probe("GetUserProfile", lambda: api._user_profile_service.GetUserProfile(
        user_profile_service_pb2.GetUserProfileRequest()))
    if profile is not None:
        p = profile.profile
        remember_personal(p.email, p.first_name, p.last_name, p.preferred_name, p.address, p.postal_code)
        for phone in p.phones:
            remember_personal(phone.number)
    await probe("ReferralHistoryApi", lambda: api._user_profile_service.ReferralHistoryApi(
        user_profile_service_pb2.ReferralHistoryApiRequest()))
    await probe("GetUserActiveEntitlements (subscriptions, trials)", lambda: subs.GetUserActiveEntitlements(
        subscription_service_pb2.GetUserActiveEntitlementsRequest()))
    await probe("GetUserPreferences", lambda: prefs.GetUserPreferences(empty_pb2.Empty()))
    await probe("GetUserPreferencesCommitID", lambda: prefs.GetUserPreferencesCommitID(empty_pb2.Empty()))
    email = (profile.profile.email if profile is not None else "") or USERNAME
    await probe("ReferralHistory", lambda: api._salesforce_service.ReferralHistory(
        salesforce_service_pb2.ReferralHistoryRequest(email=email)))
    for label, customer_id in (("account id", login.uid), ("email", email)):
        if not customer_id:
            continue
        reply = await probe(f"GetServiceAppointmentsV1 (customer = {label})",
                            lambda: api._salesforce_service.GetServiceAppointmentsV1(
                                salesforce_service_pb2.GetServiceAppointmentsV1Request(customer_id=customer_id)))
        if reply is not None:
            break


async def car_calls(api, prefs, v, tag):
    vid, vin = v.vehicle_id, v.config.vin
    log(f"Car ({tag}): {enum_name(v.config, 'model')} {enum_name(v.config, 'variant')}")

    state = await probe(f"GetVehicleState [{tag}]", lambda: api._vehicle_service.GetVehicleState(
        vehicle_state_service_pb2.GetVehicleStateRequest(vehicle_id=vid)))
    if state is not None and hasattr(state, "state"):
        remember_position(state.state.gps.location.latitude, state.state.gps.location.longitude)

    await probe(f"GetOtaVersionHistory [{tag}]", lambda: api._vehicle_service.GetOtaVersionHistory(
        vehicle_state_service_pb2.GetOtaVersionHistoryRequest(vin=vin, offset=0, limit=100)))

    doc_types = vehicle_state_service_pb2.GetDocumentInfoRequest.DESCRIPTOR.fields_by_name["document_type"].enum_type
    version = v.state.chassis.software_version
    for doc in doc_types.values:
        if doc.number == 0:
            continue
        await probe(f"GetDocumentInfo {doc.name.replace('DOCUMENT_TYPE_', '')} [{tag}]",
                    lambda: api._vehicle_service.GetDocumentInfo(vehicle_state_service_pb2.GetDocumentInfoRequest(
                        vehicle_id=vid, vin=vin, version=version, document_type=doc.number)))

    await probe(f"GetChargingAccountInfo [{tag}]", lambda: api._charging_service.GetChargingAccountInfo(
        charging_service_pb2.GetChargingAccountInfoRequest(vin=vin)))
    accounts = await probe(f"GetChargingAccountInfoV2 [{tag}]", lambda: api._charging_service.GetChargingAccountInfoV2(
        charging_service_pb2.GetChargingAccountInfoRequest(vin=vin)))

    ema_ids = [v.config.ema_id] + [a.ema_id for a in v.config.charging_accounts]
    if accounts is not None:
        ema_ids += [a.ema_id for a in accounts.charging_account]
    ema_ids = [e for e in dict.fromkeys(ema_ids) if e]
    remember_personal(*ema_ids)
    tariff_ids = []
    first_cdr = None
    for index, ema_id in enumerate(ema_ids):
        records = []
        for page in range(20):
            reply = await probe(f"GetCdrs (charging history) account {index + 1} page {page + 1} [{tag}]",
                                lambda: api._charging_service.GetCdrs(charging_service_pb2.GetCdrsRequest(
                                    ema_id=ema_id, offset=page * 50, limit=50)))
            if reply is None:
                break
            records += list(reply.cdr)
            if len(reply.cdr) < 50:
                break
        NOTES.append(f"Charging history account {index + 1} [{tag}]: {len(records)} sessions")
        for cdr in records:
            first_cdr = first_cdr or cdr.id
            for connector in cdr.location.session.connectors:
                if connector.tariff_id:
                    tariff_ids.append(connector.tariff_id)
    if first_cdr:
        await probe(f"GetCdr (one session in detail) [{tag}]", lambda: api._charging_service.GetCdr(
            charging_service_pb2.GetCdrRequest(cdr_id=first_cdr)))
    for index, tariff_id in enumerate(list(dict.fromkeys(tariff_ids))[:10]):
        await probe(f"GetTariff {index + 1} [{tag}]", lambda: api._charging_service.GetTariff(
            charging_service_pb2.GetTariffRequest(tariff_id=tariff_id)))

    lat, lon = v.state.gps.location.latitude, v.state.gps.location.longitude
    if lat and lon:
        nearby = charging_service_pb2.GetLocationsByRadiusRequest(radius=25, limit=10)
        nearby.origin.latitude = lat
        nearby.origin.longitude = lon
        await probe(f"GetLocationsByRadius (chargers near the car) [{tag}]",
                    lambda: api._charging_service.GetLocationsByRadius(nearby))

    request = sentry_service_pb2.GetEventsRequest(vehicle_id=vid, offset=0, limit=100)
    request.start_time_utc.FromDatetime(now_utc() - timedelta(days=SENTRY_DAYS))
    request.end_time_utc.FromDatetime(now_utc())
    events = await probe(f"GetEvents (Sentry, last {SENTRY_DAYS} days) [{tag}]",
                         lambda: api._sentry_service.GetEvents(request))
    if events is not None:
        await sentry_details(api, events, tag)

    await probe(f"GetUserVinPreferences [{tag}]", lambda: prefs.GetUserVinPreferences(
        user_preferences_service_pb2.GetUserVinPreferencesRequest(vin=vin)))
    model = enum_name(v.config, "model")
    for candidate in dict.fromkeys([model, model.replace("MODEL_", ""), model.replace("MODEL_", "").lower(),
                                    model.replace("MODEL_", "").capitalize()]):
        reply = await probe(f"GetUserModelPreferences (model = {candidate}) [{tag}]",
                            lambda: prefs.GetUserModelPreferences(
                                user_preferences_service_pb2.GetUserModelPreferencesRequest(model=candidate)))
        if reply is not None:
            break


async def sentry_details(api, events, tag):
    NOTES.append(f"Sentry events [{tag}]: {len(events.events)} in the last {SENTRY_DAYS} days")
    saved = 0
    for index, event in enumerate(events.events):
        if index < 5:
            await probe(f"GetEvent (Sentry event {index + 1}) [{tag}]", lambda: api._sentry_service.GetEvent(
                sentry_service_pb2.GetEventRequest(event_id=event.event_id)))
        if not DOWNLOAD_PHOTOS:
            continue
        stamp = event.recorded_at.ToDatetime().strftime("%Y-%m-%d_%H%M%S") if event.HasField("recorded_at") else f"event{index + 1}"
        for number, media in enumerate(event.media_list):
            if not media.media_download_url:
                continue
            camera = enum_name(media.media_info, "media_source").replace("MEDIA_SOURCE_", "").lower()
            dest = PRIVATE / "sentry" / stamp / f"{number + 1:02d}_{camera}.jpg"
            try:
                await asyncio.to_thread(download, media.media_download_url, dest)
                saved += 1
            except Exception as exc:
                NOTES.append(f"Sentry photo download failed [{tag}]: {type(exc).__name__}")
    if DOWNLOAD_PHOTOS:
        NOTES.append(f"Sentry photos saved under private/sentry [{tag}]: {saved}")


# ------------------------------------------------------------- watching

def write_watch_changes(history, snapshots):
    lines = [
        f"Values that changed during watching ({snapshots} snapshots, every {WATCH_EVERY_MINUTES:g} min)",
        "GPS and personal values show only that they changed.",
        "",
    ]
    for path, seen in sorted(history.items()):
        if len(seen) < 2:
            continue
        hidden = path.split(".")[-1].split("[")[0] in SENSITIVE_KEYS
        lines.append(f"{path}  ({len(seen) - 1} changes)")
        for stamp, value in seen[:40]:
            if hidden:
                value = "[changed]"
            elif isinstance(value, float) and near_car_position(value):
                value = "[blanked]"
            elif isinstance(value, str) and any(p in value for p in PERSONAL_STRINGS):
                value = "[blanked]"
            lines.append(f"    {stamp}  {show(value)}")
        if len(seen) > 40:
            lines.append(f"    ... {len(seen) - 40} more")
        lines.append("")
    (SHARE / "watch-changes.txt").write_text("\n".join(lines) + "\n")


async def watch(api):
    log(f"Watching for {WATCH_HOURS:g} hours, a snapshot every {WATCH_EVERY_MINUTES:g} minutes")
    end = time.monotonic() + WATCH_HOURS * 3600
    history = {}
    count = 0
    with (SHARE / "watch.jsonl").open("a") as out:
        while True:
            if api._token_expiry_time and api._token_expiry_time - now_utc() < timedelta(minutes=10):
                try:
                    await api.authentication_refresh()
                except Exception as exc:
                    log(f"  token refresh failed: {type(exc).__name__}")
            try:
                resp = await api._login_service.GetUserVehicles(login_session_pb2.GetUserVehiclesRequest())
            except grpc.aio.AioRpcError as exc:
                log(f"  snapshot failed: {exc.code().name}")
                if exc.code() == grpc.StatusCode.RESOURCE_EXHAUSTED:
                    await asyncio.sleep(120)
            else:
                count += 1
                stamp = datetime.now().strftime("%m-%d %H:%M:%S")
                (PRIVATE / "watch").mkdir(parents=True, exist_ok=True)
                (PRIVATE / "watch" / f"{count:05d}.bin").write_bytes(scrubbed(resp).SerializeToString())
                for car in resp.user_vehicle_data:
                    remember_position(car.state.gps.location.latitude, car.state.gps.location.longitude)
                full = strip_secrets(MessageToDict(resp, preserving_proto_field_name=True))
                unknown = unknown_tree(resp)
                rows = flatten(full, list_cap=10) + flatten_unknown(unknown, raw=True)
                for path, value in rows:
                    seen = history.setdefault(path, [])
                    if not seen or seen[-1][1] != value:
                        seen.append((stamp, value))
                out.write(json.dumps({"time": stamp, "cars": redact(full),
                                      "unknown_fields": redact_unknown(unknown)}, default=str) + "\n")
                out.flush()
                write_watch_changes(history, count)
                log(f"  snapshot {count} at {stamp}")
            if time.monotonic() >= end:
                break
            await asyncio.sleep(WATCH_EVERY_MINUTES * 60)


# ------------------------------------------------------------- main

async def main():
    if not USERNAME or not PASSWORD:
        log("LUCID_USERNAME and LUCID_PASSWORD must be set. Nothing was done.")
        return 2
    os.umask(0o022)
    for folder in (SHARE, PRIVATE):
        folder.mkdir(parents=True, exist_ok=True)
    (PRIVATE / "README.txt").write_text(
        "Everything in this folder is unredacted: VIN, GPS, names, account details and Sentry photos.\n"
        "Keep it on the NAS. Don't share it. Share only the files in ../share.\n")
    remember_personal(USERNAME)

    api = LucidAPI(region=REGION)
    subs = subscription_service_pb2_grpc.SubscriptionServiceStub(api._channel)
    prefs = user_preferences_service_pb2_grpc.UserPreferencesServiceStub(api._channel)
    device_id = stable_device_id()
    vehicles = []
    code = 0
    try:
        log(f"Logging in to Lucid ({REGION.value}) ...")
        try:
            login = await api._login_service.Login(login_session_pb2.LoginRequest(
                username=USERNAME,
                password=PASSWORD,
                notification_channel_type=NotificationChannelType.NOTIFICATION_CHANNEL_FIREBASE,
                notification_device_token=device_id,
                os=login_session_pb2.Os.OS_IOS,
                locale="en_US",
                client_name=f"python-lucidmotors/{lucidmotors.__version__}",
                device_id=device_id,
            ))
        except grpc.aio.AioRpcError as exc:
            log(f"Login failed: {record_error('Login', exc)}")
            return 1
        api._save_session(login.session_info)
        remember_personal(login.uid)
        profile = login.user_profile
        for field in ("email", "username", "first_name", "last_name", "preferred_name", "ema_id"):
            remember_personal(getattr(profile, field, ""))
        vehicles = list(login.user_vehicle_data)
        for v in vehicles:
            remember_personal(v.vehicle_id, v.config.vin, v.config.ema_id, v.config.nickname)
            remember_position(v.state.gps.location.latitude, v.state.gps.location.longitude)
        record("Login", login)
        log(f"Logged in. Cars on this account: {len(vehicles)}")

        await account_calls(api, login, subs, prefs)
        for index, v in enumerate(vehicles):
            await car_calls(api, prefs, v, f"car {index + 1}" if len(vehicles) > 1 else "car")
        write_summary(vehicles)
        log("Snapshot done.")

        if WATCH_HOURS > 0:
            await watch(api)

        try:
            await api._login_service.Logout(login_session_pb2.LogoutRequest(notification_device_token=device_id))
            log("Logged out.")
        except Exception as exc:
            log(f"Logout failed ({type(exc).__name__}); the session simply expires.")
    except Exception:
        code = 1
        NOTES.append("The probe stopped early with an error: " + redact_text(traceback.format_exc().splitlines()[-1]))
        log(redact_text(traceback.format_exc()))
    finally:
        write_summary(vehicles)
        await api.close()

    log("")
    log("Calls:")
    for r in RESULTS:
        log(f"  {'OK  ' if r['ok'] else 'FAIL'}  {r['name']}" + ("" if r["ok"] else f"  ({r['error']})"))
    log("")
    log(f"Results: {RUN_DIR}")
    log("Share only the files in the share folder.")
    return code


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
