"""Gravitas: reads your Lucid's data, keeps a history, sends alerts, serves the web page."""

import asyncio
import os
import signal
import time

import aiohttp
from aiohttp import web

from .db import DB
from .fields import CALLS
from .lucid import Lucid
from .notify import Namer, Notifier
from .settings import Secrets, Settings
from .snapshot import car_info, snapshot
from .tracker import Tracker
from .web import make_app

VERSION = "1.4.0"


class Context:
    def __init__(self, data_dir):
        os.makedirs(data_dir, exist_ok=True)
        self.data_dir = data_dir
        name = "gravitas.db"
        if not os.path.exists(os.path.join(data_dir, name)) and os.path.exists(os.path.join(data_dir, "gravity.db")):
            name = "gravity.db"     # keep using a database from before the rename
        self.db = DB(os.path.join(data_dir, name))
        self.settings = Settings(self.db, secrets_store=Secrets(os.path.join(data_dir, "account.json")))
        self.session = None
        self.notifier = Notifier(self.db, self.settings, lambda: self.session)
        self.namer = Namer(self.db, self.settings, lambda: self.session)
        self.tracker = Tracker(self.db, self.settings, self.notifier.alert, self.namer.schedule)
        self.lucid = Lucid(data_dir, self.settings)
        for call in CALLS:                       # 1.2.0 kept the latest replies in the database; they're files now
            item = self.db.get("raw:" + call)
            if item and call not in self.lucid.raw:
                self.lucid.raw[call] = item
                self.lucid._write(call + ".json", item)
        self.db.run("DELETE FROM kv WHERE key LIKE 'raw:%'")
        self.wake = asyncio.Event()
        self.next_check = None
        self.version = VERSION
        self.release_notes = {}
        self.last_sign_in = 0.0
        self.last_round = time.time()

    POLL = {"driving": "poll_drive", "charging": "poll_charge", "awake": "poll_awake", "asleep": "poll_asleep"}

    def interval(self):
        mode = self.tracker.mode()
        return mode, int(self.settings[self.POLL.get(mode, "poll_awake")])


async def extras(ctx, due):
    """Occasional reads besides the car's state: software history, accounts, Sentry, public charging."""
    lucid, db, now = ctx.lucid, ctx.db, time.time()
    s = db.get("latest") or {}
    if now >= due.get("software", 0) or (s.get("sw") and s.get("sw") != due.get("sw")):
        history = await lucid.software_history()
        if history is not None:
            db.put("software", history)
        due["software"], due["sw"] = now + 86400, s.get("sw")
    if now >= due.get("accounts", 0):
        info = await lucid.charging_accounts()
        if info is not None:
            db.put("accounts_extra", info)
        due["accounts"] = now + 86400
    sentry_every = ctx.settings["sentry_minutes"] * 60
    if sentry_every and now >= due.get("sentry", 0) and ctx.tracker.mode() != "driving":
        events = await lucid.sentry_events()
        if events is not None:
            seen = db.get("sentry_seen")
            first_run = seen is None
            seen = set(seen or [])
            for event in sorted(events, key=lambda e: e["ts"] or 0):
                if event["id"] in seen:
                    continue
                seen.add(event["id"])
                if not first_run:
                    what = {"breakin": "possible break-in", "collision": "possible collision",
                            "towing": "possible towing"}.get(event["type"], "an event")
                    await ctx.notifier.alert("sentry", "Sentry recorded " + what,
                                             "Photos are in the Lucid app", "urgent", attach=event["photo"])
            db.put("sentry_seen", sorted(seen)[-200:])
        due["sentry"] = now + sentry_every
    if now >= due.get("cdrs", 0):
        await match_public_sessions(ctx)
        due["cdrs"] = now + 3 * 3600
    if now >= due.get("prune", 0):
        db.prune(ctx.settings["keep_detail_days"])
        due["prune"] = now + 86400


async def match_public_sessions(ctx):
    """Name public sessions after the charger Lucid has on record (Electrify America and partners)."""
    pending = ctx.db.q("SELECT id,start_ts FROM charges WHERE at_home=0 AND end_ts IS NOT NULL "
                       "AND start_ts > ? AND (place IS NULL OR place NOT LIKE '%·%')", time.time() - 30 * 86400)
    if not pending:
        return
    records = await ctx.lucid.charging_history()
    for row in pending:
        match = next((r for r in records or [] if r["start"] and abs(r["start"] - row["start_ts"]) < 2700 and r["name"]), None)
        if match:
            ctx.db.update("charges", row["id"], {"place": match["name"]})


async def poll_loop(ctx):
    """Read the car forever. Nothing that goes wrong in one round may stop the loop."""
    due = {}
    while True:
        try:
            await poll_once(ctx, due)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            print(f"[poll] one round failed: {type(exc).__name__}: {exc}", flush=True)
        try:
            mode, interval = ctx.interval()
        except Exception:
            interval = 60
        if ctx.lucid.state != "ok":
            interval = max(interval, int(ctx.lucid.next_try - time.time()))
        ctx.next_check = time.time() + interval
        ctx.last_round = time.time()
        try:
            await rest(ctx, interval)
        except Exception as exc:
            print(f"[poll] waiting failed: {type(exc).__name__}: {exc}", flush=True)
            await asyncio.sleep(30)
        ctx.wake.clear()


async def poll_once(ctx, due):
    car = await ctx.lucid.fetch()
    if car is not None:
        try:
            s = snapshot(car)
            ctx.db.put("latest", s)
            ctx.db.put("car", car_info(car))
            await ctx.tracker.process(s)
            ctx.tracker.app_problem(False, "")
        except Exception as exc:          # a surprise in the data shouldn't stop the app
            import traceback
            traceback.print_exc()
            print(f"[tracker] skipped one reading: {type(exc).__name__}: {exc}", flush=True)
        try:
            await extras(ctx, due)
        except Exception as exc:
            print(f"[extras] {type(exc).__name__}: {exc}", flush=True)
    else:
        # not being signed in is a choice, not a problem to send alerts about
        problem = ctx.tracker.app_problem(ctx.lucid.state != "no_password", ctx.lucid.message)
        if problem:
            await ctx.notifier.alert(*problem)


async def rest(ctx, seconds):
    """Wait until the next check (or a "check now"), renewing the Lucid session in time on the way."""
    deadline = time.time() + seconds
    gave_up = False
    while True:
        now = time.time()
        renew = None if gave_up else ctx.lucid.renew_at()
        until = deadline if renew is None or renew >= deadline else max(renew, now + 1)
        try:
            await asyncio.wait_for(ctx.wake.wait(), timeout=max(0.0, until - now))
            return
        except asyncio.TimeoutError:
            if until >= deadline:
                return
            await ctx.lucid.keep_alive()
            if ctx.lucid.renew_at() == renew:      # couldn't renew: leave it to the next check
                gave_up = True


async def main():
    ctx = Context(os.environ.get("DATA_DIR", "/data"))
    port = int(os.environ.get("PORT", "8790"))
    ctx.session = aiohttp.ClientSession()
    app = make_app(ctx)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    print(f"[web] Gravitas {VERSION} on port {port}", flush=True)
    tasks = [asyncio.create_task(poll_loop(ctx)), asyncio.create_task(ctx.namer.run())]
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass
    await stop.wait()
    for task in tasks:
        task.cancel()
    await ctx.lucid._close()
    await ctx.session.close()
    await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
