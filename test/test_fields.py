"""The Car page's data: every field labelled and grouped, unknown fields decoded, raw replies without secrets."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from lucidmotors.gen import sentry_service_pb2  # noqa: E402

import sample  # noqa: E402
from app.fields import SECTIONS, flatten, keep, parse, to_raw  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


car = sample.timeline()[-3][1]           # charging at home
fields = flatten(car)
by = {f["path"]: f for f in fields}
check("every defined field is listed, reported or not", len(fields) > 200 and any(not f["reported"] for f in fields), len(fields))
check("labels and units", by["state.battery.charge_percent"]["label"] == "Charge" and by["state.battery.charge_percent"]["unit"] == "pct"
      and by["state.chassis.front_left_tire_pressure_bar"]["unit"] == "bar")
check("enum values in plain words", by["state.drive_mode"]["text"] == "Sport plus" and by["state.charging.energy_type"]["text"] == "AC",
      (by["state.drive_mode"]["text"], by["state.charging.energy_type"]["text"]))
check("zero enum counts as not reported", not by["state.body.front_cargo"]["reported"])
check("decoded unknown fields keep Gravitas's names", by["state.#31.#2"]["label"] == "Range at your driving"
      and by["state.#31.#2"]["unknown"] and by["state.#31.#2"]["decoded"])
check("undecoded unknown fields are listed", by["state.#31.#1"]["unknown"] and not by["state.#31.#1"]["decoded"])
check("every field has a known section", all(f["section"] in SECTIONS for f in fields))
check("personal fields are marked", by["config.vin"]["personal"] and by["state.gps.location.latitude"]["personal"]
      and not by["state.battery.charge_percent"]["personal"])
check("Status-page fields come first in each section",
      [f["label"] for f in fields if f["section"] == "Battery"][:2] == ["Charge", "Range"])

from app.fields import _entry  # noqa: E402
check("Lucid's 65535 placeholder isn't a value", not _entry("state.charging.session_minutes_remaining", 65535, "number", True)["reported"])
check("version 0.0.0 means none", not _entry("state.software_update.version_available", "0.0.0", "text", True)["reported"])

raw = to_raw(car)
check("raw has names, enum names and unknown fields", raw["state"]["power"].startswith("POWER_STATE_")
      and "#31" in raw["state"] and "#2" in raw["state"]["#31"])
check("raw reply survives being kept", parse("GetUserVehicles", {"ts": 1, "b64": keep(
    __import__("lucidmotors.gen.login_session_pb2", fromlist=["x"]).GetUserVehiclesResponse(user_vehicle_data=[car]))})
      .user_vehicle_data[0].config.vin == car.config.vin)
ev = sentry_service_pb2.GetEventsResponse()
e = ev.events.add()
e.event_id = "E1"
e.media_list.add().media_download_url = "https://example.invalid/signed?token=secret"
check("Sentry photo links are hidden in raw", "secret" not in json.dumps(to_raw(ev)))
check("only read-only replies can be kept, never the sign-in", parse("Login", {"ts": 1, "b64": ""}) is None)

print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
