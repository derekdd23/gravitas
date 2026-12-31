"""Gravitas API watcher: a maintainer's tool that notices when Lucid changes what its API sends.

Run it next to Gravitas (same image, command `python -m apiwatch`) with Gravitas's data folder
mounted read-only at /gravitas. It has no Lucid sign-in of its own: it reads the latest reply of
each read-only call that Gravitas saves in raw/, and the errors Gravitas saw, and keeps only the
shape of the replies. Changes show on its own page and, with a GitHub token, open an issue.
"""

import asyncio
import json
import os
import signal
import time

import aiohttp
import lucidmotors
from aiohttp import web

from app.fields import CALLS, parse
from app.settings import Secrets

from .shape import shape
from .watch import Watch
from .web import make_app

VERSION = "1.1.0"
STALE_MINUTES = 30


def env_number(name, default, low, high):
    try:
        return min(max(float(os.environ.get(name, "") or default), low), high)
    except ValueError:
        return default


class Watcher:
    def __init__(self, data_dir):
        os.makedirs(data_dir, exist_ok=True)
        self.data_dir = data_dir
        self.version = VERSION
        self.library = lucidmotors.__version__
        self.check_minutes = env_number("CHECK_MINUTES", 1, 0.25, 60)
        self.watch = Watch(os.path.join(data_dir, "apiwatch.json"), learn_days=env_number("LEARN_DAYS", 7, 0, 90),
                           gone_hours=env_number("GONE_HOURS", 24, 1, 720), library=self.library)
        self._forget_sign_in()
        self.source = os.path.join(os.environ.get("GRAVITAS_DATA", "/gravitas"), "raw")
        self.secrets = Secrets(os.path.join(data_dir, "secrets.json"))
        self.repo = (os.environ.get("GITHUB_REPO") or "derekdd23/gravitas").strip()
        self.wake = asyncio.Event()
        self.session = None
        self.last_check = None
        self.last_reply = None
        self.next_check = None
        self.status = "starting"
        self.message = ""
        self.github_status = None
        self.post_issue = self._post_issue

    def _forget_sign_in(self):
        """Version 1.0 signed in itself and tracked the sign-in reply; that reply isn't watched any more."""
        st = self.watch.state
        if "Login" in st["calls"]:
            st["calls"].pop("Login", None)
            st["fields"] = {k: f for k, f in st["fields"].items() if f.get("call") != "Login"}
            st["enums"] = {k: e for k, e in st["enums"].items() if e.get("call") != "Login"}
            self.watch.save()

    # ------------------------------------------------------------ GitHub
    def token(self):
        if self.secrets.has("github_token"):
            return self.secrets.get("github_token") or ""
        return (os.environ.get("GITHUB_TOKEN") or "").strip()

    def token_source(self):
        if self.secrets.has("github_token"):
            return "this page" if self.secrets.get("github_token") else None
        return "GITHUB_TOKEN in .env" if os.environ.get("GITHUB_TOKEN") else None

    def _headers(self):
        return {"Authorization": "Bearer " + self.token(), "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28", "User-Agent": f"gravitas-apiwatch/{VERSION}"}

    async def _post_issue(self, title, body):
        """Returns (url, None) or (None, error)."""
        base = f"https://api.github.com/repos/{self.repo}"
        async with self.session.post(base + "/labels", headers=self._headers(), json={
                "name": "lucid-api", "color": "5b8def", "description": "A change in what Lucid's API sends"}) as r:
            pass        # 201 made, 422 already there; anything else shows up on the issue call below
        async with self.session.post(base + "/issues", headers=self._headers(),
                                     json={"title": title[:250], "body": body, "labels": ["lucid-api"]}) as r:
            data = await r.json(content_type=None)
            if r.status == 201:
                return data.get("html_url"), None
            return None, f"GitHub answered {r.status}: {(data or {}).get('message', '')}"[:200]

    async def check_token(self):
        if not self.token():
            return "No token set"
        async with self.session.get(f"https://api.github.com/repos/{self.repo}", headers=self._headers()) as r:
            if r.status == 200:
                data = await r.json()
                if not data.get("has_issues", True):
                    return f"The token works, but issues are turned off for {self.repo}"
                return f"The token can reach {self.repo}"
            return f"GitHub answered {r.status}: check the token and that it has access to {self.repo}"

    async def post_pending(self):
        if not self.token():
            return
        for change in self.watch.state["changes"]:
            if change.get("needs_issue") and not change.get("issue"):
                if change.get("issue_tries", 0) >= 5:
                    continue
                title, body = Watch.issue_text(change)
                try:
                    url, error = await self.post_issue(title, body)
                except Exception as exc:
                    url, error = None, f"Couldn't reach GitHub ({type(exc).__name__})"
                change["issue"], change["issue_error"] = url, error
                change["issue_tries"] = change.get("issue_tries", 0) + (0 if url else 1)
                print(f"[apiwatch] issue: {url or error}", flush=True)
                self.watch.save()

    # ------------------------------------------------------------ Gravitas's saved replies
    def _read(self, name):
        try:
            with open(os.path.join(self.source, name)) as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def check(self):
        """Take in every reply and error Gravitas saved since the last check."""
        self.last_check = time.time()
        if not os.path.isdir(self.source):
            self.status = "no_source"
            self.message = (f"Can't find Gravitas's saved replies in {self.source}. Mount Gravitas's data folder "
                            "read-only at /gravitas (Gravitas 1.3.0 or newer).")
            return None
        seen = self.watch.state.setdefault("source_seen", {})
        for call in CALLS:
            item = self._read(call + ".json")
            if not item or item.get("ts", 0) <= seen.get(call, 0):
                continue
            seen[call] = item["ts"]
            reply = parse(call, item)
            if reply is None:
                self.watch.failed(call, "DECODE")
                continue
            fields, enums = shape(call, reply)
            self.watch.ok(call, fields, enums, now=item["ts"])
        errors = self._read("errors.json") or {}
        seen_err = self.watch.state.setdefault("errors_seen", {})
        for call, e in errors.items():
            if e.get("ts", 0) > seen_err.get(call, 0):
                seen_err[call] = e["ts"]
                self.watch.failed(call, e.get("code") or "UNKNOWN", now=e["ts"])
        car = self._read("GetUserVehicles.json")
        self.last_reply = car.get("ts") if car else None
        if self.last_reply is None:
            self.status, self.message = "waiting", "Gravitas hasn't saved a reply yet. Is it signed in to Lucid?"
        elif time.time() - self.last_reply > STALE_MINUTES * 60:
            self.status = "stale"
            self.message = (f"Gravitas's newest reply is {int((time.time() - self.last_reply) / 60)} min old. "
                            "Check that Gravitas is running and signed in.")
        else:
            self.status, self.message = "ok", ""
        change = self.watch.finish()
        if change:
            print(f"[apiwatch] change {change['id']}: {', '.join(change['groups'])}", flush=True)
        return change

    async def loop(self):
        while True:
            try:
                self.check()
                await self.post_pending()
            except Exception as exc:
                import traceback
                traceback.print_exc()
                print(f"[apiwatch] check failed: {type(exc).__name__}: {exc}", flush=True)
            wait = self.check_minutes * 60
            self.next_check = time.time() + wait
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=wait)
            except asyncio.TimeoutError:
                pass
            self.wake.clear()


async def main():
    watcher = Watcher(os.environ.get("DATA_DIR", "/data"))
    port = int(os.environ.get("PORT", "8790"))
    watcher.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
    runner = web.AppRunner(make_app(watcher), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    print(f"[apiwatch] Gravitas API watcher {VERSION} on port {port} (python-lucidmotors {watcher.library}), "
          f"reading {watcher.source}", flush=True)
    task = asyncio.create_task(watcher.loop())
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass
    await stop.wait()
    task.cancel()
    await watcher.session.close()
    await runner.cleanup()
