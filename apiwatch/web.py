"""The watcher's own page: what changed, how each call is doing, and the GitHub token."""

import html
import time
from datetime import datetime
from urllib.parse import urlparse

from aiohttp import web

from app.settings import local_zone

from .watch import TITLES

CSS = """
:root{--bg:#0e1013;--card:#16191e;--line:#262a31;--text:#e8eaed;--text2:#a9afb8;--text3:#7d848e;--accent:#5b9bff;--good:#4cc38a;--warn:#f0b357;--bad:#ff7a6b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1100px;margin:0 auto;padding:32px 24px 64px;display:flex;flex-direction:column;gap:20px}
h1{margin:0;font-size:28px}h2{margin:0 0 12px;font-size:18px}.eyebrow{margin:0 0 6px;color:var(--text3);font-size:12px;font-weight:600;letter-spacing:.08em;text-transform:uppercase}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px 22px}
.muted{color:var(--text2)}.faint{color:var(--text3)}.small{font-size:13px}.good{color:var(--good)}.warn{color:var(--warn)}.bad{color:var(--bad)}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--text3);font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase}code{font:13px ui-monospace,Menlo,Consolas,monospace;color:#cfd6e0}
.pill{display:inline-flex;align-items:center;gap:8px;border:1px solid var(--line);border-radius:999px;padding:4px 12px;font-size:13px;color:var(--text2)}
.dot{width:8px;height:8px;border-radius:50%}.dot.good{background:var(--good)}.dot.warn{background:var(--warn)}.dot.bad{background:var(--bad)}
button{font:inherit;font-weight:500;color:var(--text);background:#20242b;border:1px solid #333944;border-radius:8px;padding:7px 14px;cursor:pointer}
button.primary{background:var(--accent);border-color:var(--accent);color:#0e1013}button:hover{filter:brightness(1.15)}
input{font:inherit;color:var(--text);background:var(--bg);border:1px solid #333944;border-radius:8px;padding:7px 10px;min-width:280px}
form{display:inline}.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}.head{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap}
details summary{cursor:pointer;color:var(--text3)}a{color:var(--accent)}.kv{display:grid;grid-template-columns:max-content 1fr;gap:6px 18px}.kv span:nth-child(odd){color:var(--text2)}
"""


def e(value):
    return html.escape(str(value if value is not None else ""))


def when(ts):
    if not ts:
        return "never"
    secs = time.time() - ts
    if 0 <= secs < 90:
        return "just now"
    if 0 <= secs < 3600:
        return f"{int(secs / 60)} min ago"
    if -3600 < secs < 0:
        return f"in {int(-secs / 60) or 1} min"
    return datetime.fromtimestamp(ts, local_zone()).strftime("%b %-d, %-I:%M %p")


def make_app(w):
    def same_site(request):
        site = request.headers.get("Sec-Fetch-Site")
        if site is not None:
            return site in ("same-origin", "none")
        origin = request.headers.get("Origin")
        return origin is None or (origin != "null" and urlparse(origin).netloc == request.host)

    @web.middleware
    async def guard(request, handler):
        if request.method == "POST" and not same_site(request):
            return web.Response(status=403, text="Changes have to come from this page itself")
        response = await handler(request)
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    app = web.Application(middlewares=[guard])

    def page():
        st, now = w.watch.state, time.time()
        learning = w.watch.learning(now)
        status = {"ok": ("good", "Reading Gravitas's replies"), "starting": ("warn", "Starting…"),
                  "waiting": ("warn", "Waiting for Gravitas"), "stale": ("warn", "Gravitas's replies are old"),
                  "no_source": ("bad", "Can't find Gravitas's replies")}.get(w.status, ("bad", w.status))
        token_src = w.token_source()
        changes = list(reversed(st["changes"]))
        rows = []
        for c in changes[:60]:
            for kind, items in c["groups"].items():
                for i in items:
                    issue = (f'<a href="{e(c["issue"])}" target="_blank" rel="noopener">issue</a>' if c.get("issue")
                             else f'<span class="warn">{e(c.get("issue_error") or ("waiting for a GitHub token" if not token_src else "posting…"))}</span>'
                             if c.get("needs_issue") else '<span class="faint">info only</span>')
                    rows.append(f"<tr><td>{e(when(c['ts']))}</td><td>{e(TITLES.get(kind, kind))}</td><td>{e(i['call'])}</td>"
                                f"<td><code>{e(i['field'])}</code></td><td>{e(i['kind'])}</td><td>{e(i.get('detail', ''))}</td><td>{issue}</td></tr>")
        calls = "".join(
            f"<tr><td>{e(name)}</td><td>{e(c['ok'])}</td><td>{e(when(c['last_ok']))}</td>"
            f"<td class=\"{'bad' if c['fail_streak'] else 'faint'}\">{e(c['last_error'] + ' (' + str(c['fail_streak']) + ' in a row)' if c['fail_streak'] else (c['last_error'] or '–'))}</td></tr>"
            for name, c in sorted(st["calls"].items()))
        fields = sorted(st["fields"].items(), key=lambda kv: (kv[1]["call"], kv[1]["name"]))
        unknown = sum(1 for _, f in fields if f.get("unknown"))
        field_rows = "".join(
            f"<tr><td>{e(f['call'])}</td><td><code>{e(f['name'])}</code></td><td>{e(f['kind'])}</td><td>{e(f['seen'])}</td>"
            f"<td>{e(when(f['last']))}{' <span class=warn>gone</span>' if f.get('gone') else ''}</td></tr>" for _, f in fields)
        learn_text = (f"Learning what's normal until {e(when(st['learn_until']))}. Changes are only listed after that, so "
                      "fields that show up only while driving or charging are learned first."
                      if learning and st.get("learn_until") else "Learning is done: anything new is reported."
                      if st.get("learn_until") else "Learning starts with the first successful check.")
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lucid API watch</title><style>{CSS}</style></head><body><main>
<header class="head"><div><p class="eyebrow">Gravitas</p><h1>Lucid API watch</h1>
<p class="muted" style="margin:6px 0 0">Notices when Lucid changes what its API sends, so Gravitas can be updated. It keeps only field names and types, never values.</p></div>
<span class="pill"><span class="dot {status[0]}"></span>{e(status[1])}</span></header>
<section class="card"><div class="kv">
<span>Last check</span><span>{e(when(w.last_check))} · next {e(when(w.next_check))} <form method="post" action="/check"><button>Check now</button></form></span>
<span>Reads</span><span>The replies Gravitas saves (no Lucid sign-in of its own) · newest {e(when(w.last_reply))}{(' · <span class="warn">' + e(w.message) + '</span>') if w.message else ''}</span>
<span>Learning</span><span>{learn_text}{' <form method="post" action="/learning/stop"><button>Stop learning now</button></form>' if learning and st.get('learn_until') else ''}</span>
<span>Watching</span><span>{len(fields)} fields in {len(st['calls'])} calls ({unknown} not named by python-lucidmotors {e(w.library)})</span>
<span>Checks</span><span>Every new reply, looked for every {e(w.check_minutes if w.check_minutes < 1 else int(w.check_minutes))} min. Gravitas reads the car every 30 s to 3 min, and software history, charging and Sentry less often</span>
</div></section>
<section class="card"><h2>Changes</h2>{'<table><thead><tr><th>When</th><th>What</th><th>Call</th><th>Field</th><th>Type</th><th>Note</th><th>GitHub</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table>' if rows else '<p class="faint">No changes yet.</p>'}</section>
<section class="card"><h2>GitHub issues</h2>
<p class="small muted">Each change opens an issue in <a href="https://github.com/{e(w.repo)}/issues?q=label%3Alucid-api" target="_blank" rel="noopener">{e(w.repo)}</a> labelled <code>lucid-api</code>. The repository is public, so issues hold only field names and types.</p>
<p>Token: {('<span class="good">set</span> (from ' + e(token_src) + ')') if token_src else '<span class="warn">not set</span>'}{(' · ' + e(w.github_status)) if w.github_status else ''}</p>
<div class="row"><form method="post" action="/token" class="row"><input type="password" name="token" autocomplete="off" placeholder="{'Paste a new token to replace it' if token_src else 'Paste a fine-grained GitHub token'}" aria-label="GitHub token"><button class="primary">Save token</button></form>
{'<form method="post" action="/token/check"><button>Check token</button></form><form method="post" action="/token/clear"><button>Remove token</button></form>' if token_src else ''}</div>
<p class="small faint">Make one on GitHub under Settings › Developer settings › Fine-grained tokens: only the {e(w.repo.split('/')[-1])} repository, with Issues set to Read and write. The token is kept in the watcher's data folder and never shown again.</p></section>
<section class="card"><h2>Calls</h2><table><thead><tr><th>Call</th><th>Successful</th><th>Last success</th><th>Last error</th></tr></thead><tbody>{calls or '<tr><td colspan=4 class=faint>None yet</td></tr>'}</tbody></table></section>
<section class="card"><details><summary>Every field seen ({len(fields)})</summary><table style="margin-top:12px"><thead><tr><th>Call</th><th>Field</th><th>Type</th><th>Seen</th><th>Last seen</th></tr></thead><tbody>{field_rows}</tbody></table></details></section>
<p class="small faint">Gravitas API watch {e(w.version)} · read-only: it never changes anything on the car.</p>
</main></body></html>"""

    async def index(request):
        return web.Response(text=page(), content_type="text/html")

    async def healthz(request):
        return web.json_response({"ok": True, "lucid": w.status})

    async def state(request):
        st = w.watch.state
        return web.json_response({"status": w.status, "learning": w.watch.learning(), "calls": st["calls"],
                                  "changes": st["changes"][-50:], "fields": len(st["fields"])})

    def back():
        raise web.HTTPSeeOther("/")

    async def check(request):
        w.wake.set()
        back()

    async def stop_learning(request):
        w.watch.stop_learning()
        back()

    async def save_token(request):
        data = await request.post()
        token = str(data.get("token") or "").strip()
        if token:
            w.secrets.set("github_token", token[:300])
            w.github_status = None
            w.wake.set()
        back()

    async def clear_token(request):
        w.secrets.set("github_token", "")
        w.github_status = None
        back()

    async def check_token(request):
        try:
            w.github_status = await w.check_token()
        except Exception as exc:
            w.github_status = f"Couldn't reach GitHub ({type(exc).__name__})"
        back()

    app.router.add_get("/", index)
    app.router.add_get("/healthz", healthz)
    app.router.add_get("/api/state", state)
    app.router.add_post("/check", check)
    app.router.add_post("/learning/stop", stop_learning)
    app.router.add_post("/token", save_token)
    app.router.add_post("/token/clear", clear_token)
    app.router.add_post("/token/check", check_token)
    return app
