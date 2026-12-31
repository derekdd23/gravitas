"""Offline test of probe.py: fake Lucid servers, real decoding and writing."""
import asyncio
import importlib.util
import os
import shutil
import sys
import tempfile
from pathlib import Path

OUT = Path(tempfile.mkdtemp()) / "out"
shutil.rmtree(OUT, ignore_errors=True)
os.environ.update(LUCID_USERNAME="alex@example.com", LUCID_PASSWORD="hunter2", OUTPUT_DIR=str(OUT),
                  WATCH_HOURS="0.0004", DOWNLOAD_PHOTOS="true")

spec = importlib.util.spec_from_file_location("probe", str(Path(__file__).with_name("probe.py")))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
probe.WATCH_EVERY_MINUTES = 0.005

import grpc
from lucidmotors.gen import (login_session_pb2 as L, vehicle_state_service_pb2 as V, charging_service_pb2 as C,
                             sentry_service_pb2 as S, salesforce_service_pb2 as SF, user_profile_service_pb2 as UP,
                             subscription_service_pb2 as SUB, user_preferences_service_pb2 as PR)


def key(n, wt):
    return probe_varint((n << 3) | wt)


def probe_varint(x):
    out = bytearray()
    while True:
        b = x & 0x7F
        x >>= 7
        if x:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def ld(n, data):
    return key(n, 2) + probe_varint(len(data)) + data


import struct
LAT, LON = 39.7392, -104.9903
VIN = "SAMPLEVIN00000001"


def make_vehicle():
    v = V.Vehicle()
    v.vehicle_id = "veh-uuid-1234"
    v.config.vin = VIN
    v.config.ema_id = "USLCDEMA12345"
    v.config.model = 2  # MODEL_GRAVITY
    v.config.variant = 2
    v.config.nickname = "Big Blue"
    v.state.battery.charge_percent = 78.2
    v.state.battery.remaining_range = 511.0
    v.state.chassis.software_version = "3.4.12"
    v.state.chassis.odometer_km = 10319.5
    v.state.gps.location.latitude = LAT
    v.state.gps.location.longitude = LON
    v.state.cabin.interior_temp = 329.4
    v.state.cabin.exterior_temp = 1.8
    # Unknown fields inside battery: efficiency-like varint, text, nested message with a double near GPS
    extra = (key(50, 0) + probe_varint(342) + ld(51, b"Gravity GT") +
             ld(52, key(1, 1) + struct.pack("<d", LAT) + key(2, 5) + struct.pack("<f", 3.4)))
    v.state.battery.ParseFromString(v.state.battery.SerializeToString() + extra)
    return v


def rpc_error(code, details):
    return grpc.aio.AioRpcError(code, grpc.aio.Metadata(), grpc.aio.Metadata(), details=details)


class Fake:
    def __init__(self, handlers):
        self.handlers = handlers

    def __getattr__(self, name):
        async def call(request):
            h = self.handlers.get(name)
            if h is None:
                raise rpc_error(grpc.StatusCode.UNIMPLEMENTED, f"{name} not faked")
            if isinstance(h, Exception):
                raise h
            return h(request) if callable(h) else h
        return call


snap = {"n": 0}


def user_vehicles(_):
    snap["n"] += 1
    r = L.GetUserVehiclesResponse()
    car = r.user_vehicle_data.add()
    car.CopyFrom(make_vehicle())
    car.state.battery.charge_percent = 78.2 + snap["n"]
    return r


def login(_):
    r = L.LoginResponse(uid="uid-999")
    r.session_info.id_token = "SECRET-ID-TOKEN"
    r.session_info.refresh_token = "SECRET-REFRESH"
    r.session_info.expiry_time_sec = 2000000000
    r.user_profile.email = "alex@example.com"
    r.user_profile.first_name = "Alex"
    r.user_vehicle_data.add().CopyFrom(make_vehicle())
    return r


def cdrs(req):
    r = C.GetCdrsResponse()
    if req.offset == 0:
        for i in range(3):
            c = r.cdr.add(id=f"cdr-{i}", total_energy=44.4, currency="USD")
            c.location.name = "Electrify America Cranberry"
            c.location.address = "123 Main St"
            c.location.coordinates.latitude = LAT
            c.location.session.connectors.add(tariff_id="tariff-1")
    return r


def events(_):
    r = S.GetEventsResponse()
    e = r.events.add(event_id="ev-1", vehicle_id="veh-uuid-1234")
    m = e.media_list.add(media_download_url="https://example.invalid/photo.jpg")
    m.media_info.media_source = 1
    return r


def vstate(req):
    r = V.GetVehicleStateResponse(vehicle_id=req.vehicle_id)
    r.state.CopyFrom(make_vehicle().state)
    return r


login_service = Fake({"Login": login, "GetUserVehicles": user_vehicles,
                      "GetSubscription": L.GetSubscriptionResponse(subscriptions=[1, 2]),
                      "Logout": L.LogoutResponse()})
vehicle_service = Fake({"GetVehicleState": vstate,
                        "GetOtaVersionHistory": V.GetOtaVersionHistoryResponse(total=2),
                        "GetDocumentInfo": lambda req: V.GetDocumentInfoResponse(url=f"https://lucid/doc/{req.document_type}")})
charging_service = Fake({"GetCdrs": cdrs, "GetCdr": C.GetCdrResponse(),
                         "GetChargingAccountInfo": rpc_error(grpc.StatusCode.NOT_FOUND, "no account for alex@example.com"),
                         "GetChargingAccountInfoV2": C.GetChargingAccountInfoV2Response(),
                         "GetTariff": C.GetTariffResponse(),
                         "GetLocationsByRadius": C.GetLocationsByRadiusResponse()})
sentry_service = Fake({"GetEvents": events, "GetEvent": S.GetEventResponse()})
salesforce_service = Fake({"ReferralHistory": SF.ReferralHistoryResponse(message="ok"),
                           "GetServiceAppointmentsV1": rpc_error(grpc.StatusCode.INVALID_ARGUMENT, "bad customer")})
profile_service = Fake({"GetUserProfile": UP.GetUserProfileResponse(profile=UP.UserProfile(email="alex@example.com", first_name="Alex")) if hasattr(UP, "UserProfile") else UP.GetUserProfileResponse(),
                        "ReferralHistoryApi": UP.ReferralHistoryApiResponse()})
subs = Fake({"GetUserActiveEntitlements": SUB.GetUserActiveEntitlementsResponse()})
prefs = Fake({"GetUserPreferences": PR.GetUserPreferencesResponse(),
              "GetUserPreferencesCommitID": PR.GetUserPreferencesCommitIDResponse(commit_ns=5),
              "GetUserVinPreferences": PR.GetUserVinPreferencesResponse(),
              "GetUserModelPreferences": lambda req: (_ for _ in ()).throw(rpc_error(grpc.StatusCode.INVALID_ARGUMENT, "bad model")) if req.model != "GRAVITY" else PR.GetUserModelPreferencesResponse()})

RealAPI = probe.LucidAPI


class FakeAPI(RealAPI):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._login_service = login_service
        self._vehicle_service = vehicle_service
        self._charging_service = charging_service
        self._sentry_service = sentry_service
        self._salesforce_service = salesforce_service
        self._user_profile_service = profile_service


probe.LucidAPI = FakeAPI
probe.subscription_service_pb2_grpc.SubscriptionServiceStub = lambda ch: subs
probe.user_preferences_service_pb2_grpc.UserPreferencesServiceStub = lambda ch: prefs
probe.download = lambda url, dest: (dest.parent.mkdir(parents=True, exist_ok=True), dest.write_bytes(b"jpg"))[1]

code = asyncio.run(probe.main())
print("exit code", code)

# Nothing secret anywhere, nothing personal in share/.
problems = []
for f in OUT.rglob("*"):
    if not f.is_file():
        continue
    data = f.read_bytes()
    for secret in (b"SECRET-ID-TOKEN", b"SECRET-REFRESH", b"hunter2"):
        if secret in data:
            problems.append(f"{secret.decode()} in {f.relative_to(OUT)}")
    if "share" in f.parts:
        for personal in (VIN, "alex@example.com", "Big Blue", f"{LAT:.4f}", f"{LON:.4f}"):
            if personal.encode() in data:
                problems.append(f"{personal} in {f.relative_to(OUT)}")
print("\n".join(problems) or "No secrets anywhere and nothing personal in share/.")
sys.exit(1 if problems or code else 0)
