"""Remembers the shape of Lucid's replies and decides what counts as a change.

Changes it reports (after the learning period):
- a field Lucid sends that python-lucidmotors doesn't know (an "unknown" field number)
- a field Lucid didn't send before (the library knows it)
- an enum value the library doesn't know
- a field that was in nearly every reply and has stopped appearing
- a field whose type changed
- a call that used to work and now keeps failing in a way that isn't a network hiccup
"""

import json
import os
import time
from datetime import datetime, timezone

PERSISTENT_ERRORS = {"UNIMPLEMENTED", "NOT_FOUND", "INVALID_ARGUMENT", "FAILED_PRECONDITION",
                     "PERMISSION_DENIED", "OUT_OF_RANGE", "DECODE"}
ISSUE_TYPES = ("unknown_field", "new_field", "unknown_enum", "gone", "type_changed", "call_failing")
TITLES = {
    "unknown_field": "Lucid sends fields python-lucidmotors doesn't know yet",
    "new_field": "Lucid sends fields it didn't send before",
    "unknown_enum": "Lucid sends values python-lucidmotors doesn't know yet",
    "gone": "Fields that were in nearly every reply have stopped appearing",
    "type_changed": "Fields whose type changed",
    "call_failing": "Calls that used to work keep failing",
    "named": "python-lucidmotors now names these fields",
    "back": "Fields that came back",
}
SHORT = {"unknown_field": "new unknown field", "new_field": "new field", "unknown_enum": "unknown value",
         "gone": "field gone", "type_changed": "type change", "call_failing": "failing call"}


def utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _comparable(kind):
    return kind


class Watch:
    def __init__(self, path, learn_days=7, gone_hours=24, library=""):
        self.path = path
        self.learn_days = learn_days
        self.gone_hours = gone_hours
        self.library = library
        self.state = {"first_ok": None, "learn_until": None, "calls": {}, "fields": {}, "enums": {},
                      "changes": [], "next_id": 1, "library": library}
        if path and os.path.exists(path):
            try:
                with open(path) as f:
                    self.state.update(json.load(f))
            except (OSError, ValueError):
                print("[apiwatch] couldn't read the saved state; starting fresh", flush=True)
        self.pending = []           # (type, call, item) found during the current check

    # ------------------------------------------------------------ helpers
    def save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f)
        os.replace(tmp, self.path)

    def learning(self, now=None):
        until = self.state.get("learn_until")
        return until is None or (now or time.time()) < until

    def stop_learning(self):
        self.state["learn_until"] = time.time() - 1
        self.save()

    def _call(self, call):
        return self.state["calls"].setdefault(call, {"ok": 0, "fail_streak": 0, "last_ok": None, "last_error": None,
                                                     "last_try": None, "reported_failing": False})

    # ------------------------------------------------------------ results of one call
    def ok(self, call, fields, enums, now=None):
        now = now or time.time()
        if self.state["first_ok"] is None:
            self.state["first_ok"] = now
            self.state["learn_until"] = now + self.learn_days * 86400
        learning = self.learning(now)
        c = self._call(call)
        c["ok"] += 1
        c["fail_streak"], c["last_ok"], c["last_try"], c["reported_failing"] = 0, now, now, False
        known = self.state["fields"]
        for key, info in fields.items():
            f = known.get(key)
            if f is None:
                known[key] = {"call": call, "name": info["name"], "kind": info["kind"], "unknown": info["unknown"],
                              "first": now, "last": now, "seen": 1, "ok_at_first": c["ok"] - 1, "ok_at_last": c["ok"],
                              "learned": learning, "gone": False}
                if not learning:
                    self.pending.append(("unknown_field" if info["unknown"] else "new_field", call, key))
                continue
            f["seen"] += 1
            f["last"], f["ok_at_last"] = now, c["ok"]
            if f["name"] != info["name"]:
                if f.get("unknown") and not info["unknown"]:
                    self.pending.append(("named", call, key))
                f["name"] = info["name"]
            if _comparable(f["kind"]) != _comparable(info["kind"]) and not (f.get("unknown") and not info["unknown"]):
                if not learning:
                    self.pending.append(("type_changed", call, key, f["kind"]))
            f["kind"], f["unknown"] = info["kind"], info["unknown"]
            if f.get("gone"):
                f["gone"] = False
                self.pending.append(("back", call, key))
        for key, info in enums.items():
            e = self.state["enums"].setdefault(key, {"call": call, "name": info["name"], "enum": info["enum"], "values": {}})
            for value in info["values"]:
                if str(value) not in e["values"]:
                    e["values"][str(value)] = now
                    if not learning:
                        self.pending.append(("unknown_enum", call, key, value))
        self._check_gone(call, now)

    def _check_gone(self, call, now):
        c = self._call(call)
        for key, f in self.state["fields"].items():
            if f["call"] != call or f.get("gone"):
                continue
            present_for = max(1, f["ok_at_last"] - f["ok_at_first"])
            missed = c["ok"] - f["ok_at_last"]
            if f["seen"] >= 20 and f["seen"] / present_for >= 0.9 and missed >= 10 \
                    and now - f["last"] >= self.gone_hours * 3600:
                f["gone"] = True
                self.pending.append(("gone", call, key))

    def failed(self, call, code, now=None):
        now = now or time.time()
        c = self._call(call)
        c["fail_streak"] += 1
        c["last_error"], c["last_try"] = code, now
        if code in PERSISTENT_ERRORS and c["ok"] > 0 and c["fail_streak"] >= 3 and not c["reported_failing"]:
            c["reported_failing"] = True
            self.pending.append(("call_failing", call, None, code))

    # ------------------------------------------------------------ after a check
    def finish(self, now=None):
        """Turn what this check found into one change record. Returns it, or None."""
        now = now or time.time()
        found, self.pending = self.pending, []
        if not found:
            self.save()
            return None
        groups = {}
        for entry in found:
            kind, call, key = entry[0], entry[1], entry[2]
            f = self.state["fields"].get(key) if key else None
            item = {"call": call, "field": f["name"] if f else "", "kind": f["kind"] if f else ""}
            if kind == "unknown_enum":
                e = self.state["enums"][key]
                item.update(field=e["name"], kind="enum " + e["enum"], detail=f"value {entry[3]}")
            elif kind == "type_changed":
                item["detail"] = f"was {entry[3]}"
            elif kind == "call_failing":
                item.update(field="(whole call)", kind="", detail=entry[3])
            groups.setdefault(kind, []).append(item)
        change = {"id": self.state["next_id"], "ts": now, "groups": groups, "library": self.library,
                  "issue": None, "issue_error": None,
                  "needs_issue": any(k in ISSUE_TYPES for k in groups)}
        self.state["next_id"] += 1
        self.state["changes"] = (self.state["changes"] + [change])[-200:]
        self.save()
        return change

    # ------------------------------------------------------------ GitHub issue text (no values, ever)
    @staticmethod
    def issue_text(change):
        groups = {k: v for k, v in change["groups"].items() if k in ISSUE_TYPES}
        parts = [f"{len(v)} {SHORT[k]}{'s' if len(v) != 1 else ''}" for k, v in groups.items()]
        calls = sorted({i["call"] for v in groups.values() for i in v})
        title = f"Lucid API change: {', '.join(parts)} in {', '.join(calls)}"
        lines = ["The Gravitas API watcher noticed a change in what Lucid's API sends.", ""]
        for kind, items in groups.items():
            lines += [f"### {TITLES[kind]}", "", "| Call | Field | Type | Note |", "|---|---|---|---|"]
            for i in items:
                lines.append(f"| {i['call']} | `{i['field']}` | {i['kind']} | {i.get('detail', '')} |")
            lines.append("")
        lines += ["### What to look at", ""]
        if "unknown_field" in groups or "unknown_enum" in groups:
            lines.append("- Check whether a newer python-lucidmotors names these (Dependabot opens a pull request when "
                         "one comes out). If a field is useful, decode it in `app/snapshot.py`.")
        if "new_field" in groups:
            lines.append("- Lucid started sending these. See if the page should show them.")
        if "gone" in groups or "type_changed" in groups:
            lines.append("- Check `app/snapshot.py` and the page for anything that uses these fields.")
        if "call_failing" in groups:
            lines.append("- Check python-lucidmotors' issues and releases; Lucid may have changed or retired the call.")
        lines += ["", f"<sub>Field names and types only: the watcher never records values. "
                      f"python-lucidmotors {change.get('library') or '?'} · found {utc(change['ts'])}</sub>"]
        return title, "\n".join(lines)
