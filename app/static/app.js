'use strict';
/* Gravitas web page. Plain JavaScript, no build step. */

const S = { units: 'us', charts: {}, maps: [], timer: null, page: null, ov: null, trips: null,
  cfg: { currency: '$', map_tiles: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', map_attribution: '&copy; OpenStreetMap contributors', map_darken: true } };
const KM = 1.609344;
const main = document.getElementById('main');
const $ = (sel, el = document) => el.querySelector(sel);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/* ------------------------------------------------------------------ units */
const us = () => S.units !== 'metric';
const num = (v, d = 0) => (v == null || isNaN(v)) ? '–' : Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
const distV = km => us() ? km / KM : km;
const dU = () => us() ? 'mi' : 'km';
const dist = (km, d = 1) => km == null ? '–' : `${num(distV(km), d)} ${dU()}`;
const tempV = c => us() ? c * 9 / 5 + 32 : c;
const temp = c => c == null ? '–' : `${num(tempV(c))}°${us() ? 'F' : 'C'}`;
const pressV = bar => us() ? bar * 14.5038 : bar;
const press = bar => bar == null ? '–' : num(pressV(bar), us() ? 0 : 2);
const pU = () => us() ? 'psi' : 'bar';
const speedV = kmh => us() ? kmh / KM : kmh;
const spd = kmh => kmh == null ? '–' : `${num(speedV(kmh))} ${us() ? 'mph' : 'km/h'}`;
const effV = (km, kwh) => (!kwh || kwh <= 0 || !km || km <= 0) ? null : (us() ? (km / KM) / kwh : kwh / km * 100);
const effU = () => us() ? 'mi/kWh' : 'kWh/100 km';
const eff = (km, kwh) => { const v = effV(km, kwh); return v == null ? '–' : `${num(v, 1)} ${effU()}`; };
const effWh = whmi => !whmi ? '–' : us() ? `${num(1000 / whmi, 1)} mi/kWh` : `${num(whmi / KM / 10, 1)} kWh/100 km`;
const cur = () => S.cfg.currency || '$';
const money = v => v == null ? '–' : `${cur()}${num(v, 2)}`;
const kwh = (v, d = 1) => v == null ? '–' : `${num(v, d)} kWh`;
const pct = v => v == null ? '–' : `${num(v)}%`;
const cents = rate => cur() === '$' ? `${num(rate * 100, rate * 100 % 1 ? 1 : 0)}¢/kWh` : `${cur()}${num(rate, rate < 1 ? 3 : 2)}/kWh`;

/* ------------------------------------------------------------------ time */
const D = ts => new Date(ts * 1000);
const clock = ts => D(ts).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
const sameDay = (a, b) => a.toDateString() === b.toDateString();
function dayName(ts) {
  const d = D(ts), now = new Date(), y = new Date(Date.now() - 864e5);
  if (sameDay(d, now)) return 'Today';
  if (sameDay(d, y)) return 'Yesterday';
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', ...(d.getFullYear() !== now.getFullYear() ? { year: 'numeric' } : {}) });
}
const when = ts => ts ? `${dayName(ts)}, ${clock(ts)}` : '–';
const span = (a, b) => b ? `${clock(a)} – ${clock(b)}` : `${clock(a)} – now`;
function dur(s) { if (s == null) return '–'; const m = Math.max(0, Math.round(s / 60)); return m < 60 ? `${m} min` : `${Math.floor(m / 60)}h ${m % 60}m`; }
function ago(ts) {
  if (!ts) return 'never';
  const s = Date.now() / 1000 - ts;
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return when(ts);
}
const cap = t => t ? t.charAt(0).toUpperCase() + t.slice(1) : '';
const words = t => t ? String(t).replace(/_/g, ' ') : '';

/* ------------------------------------------------------------------ api */
async function api(path, opts) {
  const r = await fetch(path, opts);
  let data = null;
  try { data = await r.json(); } catch (e) { /* not json */ }
  if (!r.ok) throw new Error((data && data.error) || `The app answered ${r.status}`);
  return data;
}
const post = (path, data) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}) });
const del = path => api(path, { method: 'DELETE' });
function toast(text) {
  const t = document.createElement('div');
  t.className = 'toast'; t.setAttribute('role', 'status'); t.textContent = text;
  document.body.appendChild(t); setTimeout(() => t.remove(), 2600);
}

/* ------------------------------------------------------------------ icons */
const svg = (d, size = 16) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const IC = {
  bolt: svg('<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>'),
  car: svg('<path d="M5 17h14M6 17v2M18 17v2M3 13l2-6h14l2 6v4H3z"/><circle cx="7.5" cy="13.5" r="1"/><circle cx="16.5" cy="13.5" r="1"/>'),
  moon: svg('<path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z"/>'),
  plug: svg('<path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4"/>'),
  bell: svg('<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>'),
  alert: svg('<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>'),
  check: svg('<path d="M20 6 9 17l-5-5"/>'),
  refresh: svg('<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>'),
  down: svg('<path d="M12 3v12M6 11l6 6 6-6M5 21h14"/>'),
  pin: svg('<path d="M12 21s-7-6.1-7-11a7 7 0 0 1 14 0c0 4.9-7 11-7 11z"/><circle cx="12" cy="10" r="2.5"/>'),
};
const ALERT_ICON = { charge_done: IC.bolt, charge_problem: IC.alert, low: IC.alert, plugin: IC.plug, unlocked: IC.alert,
  open: IC.alert, tire: IC.alert, alarm: IC.alert, sentry: IC.alert, occupant: IC.alert, update: IC.down, fault: IC.alert,
  battery_warning: IC.alert, keep_climate: IC.alert, sentry_usb: IC.alert, lights: IC.alert,
  home: IC.pin, app: IC.alert, test: IC.check };

/* ------------------------------------------------------------------ tooltip */
const tipEl = document.getElementById('tip');
function showTip(html, x, y) {
  tipEl.innerHTML = html; tipEl.classList.remove('hidden');
  const w = tipEl.offsetWidth, h = tipEl.offsetHeight;
  let left = x + 14, top = y - h - 10;
  if (left + w > window.scrollX + document.documentElement.clientWidth - 8) left = x - w - 14;
  if (top < window.scrollY + 4) top = y + 16;
  tipEl.style.left = `${left}px`; tipEl.style.top = `${top}px`;
}
const hideTip = () => tipEl.classList.add('hidden');

/* ------------------------------------------------------------------ charts */
function niceTicks(min, max, count = 4) {
  if (min === max) { min -= 1; max += 1; }
  const raw = (max - min) / count, mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw) || raw;
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step, out = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(+v.toFixed(10));
  return out;
}
function timeTicks(t0, t1, width) {
  const spanS = t1 - t0, n = Math.max(2, Math.floor(width / 90));
  const steps = [60, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800, 2592000];
  const step = steps.find(s => spanS / s <= n) || 2592000;
  const out = [], base = new Date(t0 * 1000);
  if (step >= 86400) base.setHours(0, 0, 0, 0); else base.setMinutes(0, 0, 0);
  for (let t = base.getTime() / 1000; t <= t1; t += step) if (t >= t0) out.push(t);
  const fmt = step >= 86400 ? (t => D(t).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })) : clock;
  return out.map(t => ({ t, label: fmt(t) }));
}

/* points: [{x, y, tip}] in data units; opts: {height, yMin, yMax, yFmt, xTime, refs:[{y,label}], color, unit} */
function lineChart(el, points, opts) {
  const W = Math.max(260, el.clientWidth), H = opts.height || 170, m = { l: 44, r: 14, t: 12, b: 26 };
  const pts = points.filter(p => p.y != null && !isNaN(p.y));
  if (pts.length < 2) { el.innerHTML = `<p class="empty">${esc(opts.empty || 'Not enough data yet.')}</p>`; return; }
  const xs = pts.map(p => p.x), ys = pts.map(p => p.y).concat((opts.refs || []).map(r => r.y));
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const ticks = niceTicks(opts.yMin ?? Math.min(...ys), opts.yMax ?? Math.max(...ys), 4);
  const y0 = opts.yMin ?? ticks[0], y1 = opts.yMax ?? ticks[ticks.length - 1];
  const X = x => m.l + (x1 === x0 ? 0.5 : (x - x0) / (x1 - x0)) * (W - m.l - m.r);
  const Y = y => m.t + (1 - (y - y0) / ((y1 - y0) || 1)) * (H - m.t - m.b);
  const color = opts.color || 'var(--s1)';
  let s = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(opts.label || 'Chart')}" tabindex="0">`;
  for (const t of ticks) if (t >= y0 && t <= y1) s += `<line class="grid" x1="${m.l}" x2="${W - m.r}" y1="${Y(t)}" y2="${Y(t)}"/><text class="axis" x="${m.l - 8}" y="${Y(t) + 4}" text-anchor="end">${esc((opts.yFmt || num)(t))}</text>`;
  const xt = opts.xTime ? timeTicks(x0, x1, W - m.l - m.r) : (opts.xTicks || []);
  for (const t of xt) s += `<text class="axis" x="${X(t.t)}" y="${H - 6}" text-anchor="middle">${esc(t.label)}</text>`;
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${X(p.x).toFixed(1)},${Y(p.y).toFixed(1)}`).join('');
  const base = Y(Math.max(y0, Math.min(y1, opts.areaBase ?? y0)));
  if (opts.area !== false) s += `<path d="${line}L${X(pts[pts.length - 1].x).toFixed(1)},${base}L${X(pts[0].x).toFixed(1)},${base}Z" fill="${color}" opacity=".1"/>`;
  for (const r of opts.refs || []) s += `<line class="ref" x1="${m.l}" x2="${W - m.r}" y1="${Y(r.y)}" y2="${Y(r.y)}"/><text class="reflabel" x="${W - m.r}" y="${Y(r.y) - 5}" text-anchor="end">${esc(r.label)}</text>`;
  s += `<path d="${line}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
  const last = pts[pts.length - 1];
  s += `<circle cx="${X(last.x)}" cy="${Y(last.y)}" r="4" fill="${color}" stroke="var(--card)" stroke-width="2"/>`;
  s += `<line class="xh hidden" y1="${m.t}" y2="${H - m.b}" stroke="var(--text3)" stroke-width="1"/><circle class="xd hidden" r="4.5" fill="${color}" stroke="var(--card)" stroke-width="2"/>`;
  s += `<rect class="hit" x="${m.l}" y="0" width="${W - m.l - m.r}" height="${H}"/></svg>`;
  el.innerHTML = s;
  const svgEl = el.querySelector('svg'), xh = svgEl.querySelector('.xh'), xd = svgEl.querySelector('.xd');
  let idx = pts.length - 1;
  const show = (i, cx, cy) => {
    idx = i; const p = pts[i];
    xh.setAttribute('x1', X(p.x)); xh.setAttribute('x2', X(p.x)); xd.setAttribute('cx', X(p.x)); xd.setAttribute('cy', Y(p.y));
    xh.classList.remove('hidden'); xd.classList.remove('hidden');
    showTip(p.tip || `<b>${esc((opts.yFmt || num)(p.y))}</b>`, cx, cy);
  };
  const hide = () => { xh.classList.add('hidden'); xd.classList.add('hidden'); hideTip(); };
  svgEl.addEventListener('pointermove', e => {
    const rect = svgEl.getBoundingClientRect(), px = (e.clientX - rect.left) * W / rect.width;
    let best = 0; pts.forEach((p, i) => { if (Math.abs(X(p.x) - px) < Math.abs(X(pts[best].x) - px)) best = i; });
    show(best, e.pageX, e.pageY);
  });
  svgEl.addEventListener('pointerleave', hide);
  svgEl.addEventListener('blur', hide);
  const kb = () => { const rect = svgEl.getBoundingClientRect(); show(idx, rect.left + window.scrollX + X(pts[idx].x) * rect.width / W, rect.top + window.scrollY + Y(pts[idx].y)); };
  svgEl.addEventListener('focus', kb);
  svgEl.addEventListener('keydown', e => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { idx = Math.max(0, Math.min(pts.length - 1, idx + (e.key === 'ArrowLeft' ? -1 : 1))); kb(); e.preventDefault(); }
  });
}

/* data: [{label, values:[...], tip}], series: [{name, color}] — stacked columns */
function barChart(el, data, series, opts = {}) {
  const W = Math.max(260, el.clientWidth), H = opts.height || 190, m = { l: 44, r: 10, t: 12, b: 26 };
  const totals = data.map(d => d.values.reduce((a, b) => a + (b || 0), 0));
  if (!totals.some(t => t > 0) && !opts.allowEmpty) { el.innerHTML = `<p class="empty">${esc(opts.empty || 'Nothing yet.')}</p>`; return; }
  const ticks = niceTicks(0, Math.max(...totals, opts.minMax || 1), 4), top = ticks[ticks.length - 1];
  const band = (W - m.l - m.r) / data.length, bw = Math.min(24, Math.max(3, band * 0.6));
  const Y = v => m.t + (1 - v / top) * (H - m.t - m.b);
  let s = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(opts.label || 'Chart')}">`;
  for (const t of ticks) s += `<line class="grid" x1="${m.l}" x2="${W - m.r}" y1="${Y(t)}" y2="${Y(t)}"/><text class="axis" x="${m.l - 8}" y="${Y(t) + 4}" text-anchor="end">${esc((opts.yFmt || num)(t))}</text>`;
  const every = Math.max(1, Math.ceil(data.length / Math.floor((W - m.l - m.r) / 34)));
  data.forEach((d, i) => {
    const cx = m.l + band * (i + 0.5), x = cx - bw / 2;
    if (i % every === 0 || i === data.length - 1) s += `<text class="axis" x="${cx}" y="${H - 6}" text-anchor="middle">${esc(d.label)}</text>`;
    let acc = 0; const segs = d.values.map((v, k) => ({ v: v || 0, k })).filter(g => g.v > 0);
    segs.forEach((g, j) => {
      const yTop = Y(acc + g.v), yBot = Y(acc) - (j > 0 ? 2 : 0), h = Math.max(0, yBot - yTop);
      const r = j === segs.length - 1 ? Math.min(4, h, bw / 2) : 0;
      const path = `M${x},${yBot}V${yTop + r}Q${x},${yTop} ${x + r},${yTop}H${x + bw - r}Q${x + bw},${yTop} ${x + bw},${yTop + r}V${yBot}Z`;
      s += `<path class="bar" d="${path}" fill="${series[g.k].color}"/>`;
      acc += g.v;
    });
    if (opts.capLabels && totals[i] > 0) s += `<text class="axis" x="${cx}" y="${Y(totals[i]) - 6}" text-anchor="middle" style="fill:var(--text2)">${esc((opts.capFmt || opts.yFmt || num)(totals[i]))}</text>`;
    s += `<rect class="hit" data-i="${i}" x="${cx - band / 2}" y="${m.t}" width="${band}" height="${H - m.t - m.b}" tabindex="${totals[i] > 0 ? 0 : -1}"/>`;
  });
  s += '</svg>';
  el.innerHTML = s;
  const tipFor = i => data[i].tip || `<div class="small faint">${esc(data[i].label)}</div>` + series.map((sr, k) => `<div><span class="key" style="background:${sr.color}"></span><b>${esc((opts.yFmt || num)(data[i].values[k] || 0))}</b> <span class="faint">${esc(sr.name)}</span></div>`).join('');
  el.querySelectorAll('.hit').forEach(h => {
    const i = +h.dataset.i;
    h.addEventListener('pointermove', e => showTip(tipFor(i), e.pageX, e.pageY));
    h.addEventListener('pointerleave', hideTip);
    h.addEventListener('focus', () => { const r = h.getBoundingClientRect(); showTip(tipFor(i), r.left + window.scrollX + r.width / 2, r.top + window.scrollY + 20); });
    h.addEventListener('blur', hideTip);
  });
}

function tableView(head, rows) {
  if (!rows.length) return '';
  return `<details class="tableview"><summary>View as table</summary><div class="scroll"><table class="t"><thead><tr>${head.map((h, i) => `<th scope="col"${i ? ' class="r"' : ''}>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map((c, i) => i ? `<td class="r">${esc(c)}</td>` : `<th scope="row">${esc(c)}</th>`).join('')}</tr>`).join('')}</tbody></table></div></details>`;
}

function mountCharts() {
  document.querySelectorAll('[data-chart]').forEach(el => { const fn = S.charts[el.dataset.chart]; if (fn) fn(el); });
}
let resizeTimer;
window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(mountCharts, 150); });

/* ------------------------------------------------------------------ maps */
function makeMap(el) {
  if (!window.L) { el.innerHTML = '<p class="empty" style="padding:16px">The map couldn\'t load (no internet in this browser?).</p>'; return null; }
  const map = L.map(el, { zoomControl: true, attributionControl: true, scrollWheelZoom: false });
  el.classList.toggle('map-darken', !!S.cfg.map_darken);
  L.tileLayer(S.cfg.map_tiles, { attribution: S.cfg.map_attribution, maxZoom: 19, subdomains: 'abcd',
    referrerPolicy: 'strict-origin-when-cross-origin' }).addTo(map);
  S.maps.push(map);
  return map;
}
const pinIcon = color => window.L && L.divIcon({ className: '', html: `<div class="pin" style="background:${color}"></div>`, iconSize: [14, 14], iconAnchor: [7, 7] });
function clearMaps() { S.maps.forEach(m => m.remove()); S.maps = []; }
function dropCar3d() { clearInterval(S.c3timer); S.c3timer = null; if (S.car3d) { S.car3d.dispose(); S.car3d = null; } }
const FMT3D = { esc, cap, words, press, pU, pct, num, temp, dist, carName: (c, s) => carName(c, s) };
function showCar3d(o) {
  if (S.car3d) { S.car3d.update(o.s, o.car); return; }
  if (S.car3dLoading) return;
  S.car3dLoading = true;
  import(`/static/car3d.js?v=${encodeURIComponent(S.cfg.version || '')}`).then(m => {
    S.car3dLoading = false;
    const el = $('#c3-mount');
    if (!el || S.car3d) return;
    S.car3d = m.mount(el, S.ov.s, S.ov.car || {}, FMT3D);
  }).catch(e => {
    S.car3dLoading = false;
    const el = $('#c3-mount');
    if (el) el.innerHTML = `<p class="muted">Couldn't load the 3D car: ${esc(e.message)}</p>`;
  });
}

/* ------------------------------------------------------------------ shared bits */
function carName(car, s) {
  if (car && car.nickname) return car.nickname;
  const model = (car && car.model) || (s && s.model) || 'gravity', variant = (car && car.variant) || (s && s.variant) || '';
  return `Lucid ${cap(model)}${variant ? ' ' + cap(words(variant)) : ''}`;
}
const route = t => `${esc(t.start_place || 'Unnamed place')} → ${esc(t.end_place || 'Unnamed place')}`;
const tripKm = t => (t.end_odo ?? 0) - (t.start_odo ?? 0);
const tripKwh = t => (t.start_kwh != null && t.end_kwh != null) ? t.start_kwh - t.end_kwh : null;
const chargeCost = c => c.cost_manual != null ? c.cost_manual : c.cost;
function statusPill(st) {
  if (!st) return '';
  const map = { ok: ['good', `Live · checks every ${st.interval < 60 ? st.interval + ' s' : Math.round(st.interval / 60) + ' min'}`],
    starting: ['warn', 'Starting…'], login_failed: ['bad', 'Lucid sign-in failed'], no_password: ['bad', 'Not signed in to Lucid'],
    offline: ['warn', "Can't reach Lucid"], throttled: ['warn', 'Lucid asked us to slow down'] };
  const [cls, text] = map[st.state] || ['warn', st.state];
  return `<span class="pill"><span class="dot ${cls}"></span>${esc(text)}</span>`;
}
function problemBanner(st) {
  if (!st || st.state === 'ok' || st.state === 'starting') return '';
  const fix = {
    login_failed: 'Check your email and password under Settings › Lucid account. The app waits between attempts so Lucid doesn\'t lock your account.',
    no_password: 'Sign in with the email and password you use for the Lucid app.',
    offline: 'The app keeps retrying by itself.', throttled: 'The app slows down for a few minutes, then carries on.',
  }[st.state] || '';
  return `<div class="banner bad" role="alert"><span class="bad">${IC.alert}</span><div class="grow"><b>${esc(st.message || 'Problem reaching Lucid')}</b><p class="muted small">${esc(fix)} ${st.last_ok ? ` Last good reading: ${esc(ago(st.last_ok))}.` : ''}</p></div>${st.state === 'login_failed' ? '<button data-act="retry-login">Try again now</button>' : ''}${(st.state === 'login_failed' || st.state === 'no_password') && S.page !== 'settings' ? '<a class="btn primary" href="#/settings">Sign in</a>' : ''}</div>`;
}
function alertList(rows, full) {
  if (!rows || !rows.length) return `<p class="empty">No alerts yet.</p>`;
  return `<ul class="alerts">${rows.map(a => `<li><span class="ic ${esc(a.level)}">${ALERT_ICON[a.key] || IC.bell}</span><div style="flex:1;min-width:0"><div style="display:flex;justify-content:space-between;gap:8px"><b style="font-weight:600">${esc(a.title)}</b><span class="small faint" style="white-space:nowrap">${esc(when(a.ts))}</span></div><div class="small muted">${esc(a.body)}</div>${full && !a.sent ? `<div class="small warn">Not sent to your phone: ${esc(a.error || '')}</div>` : ''}</div></li>`).join('')}</ul>`;
}
const tile = (k, v, sub, cls) => `<div class="tile"><div class="k">${k}</div><div class="v ${cls || ''}">${v}</div>${sub ? `<div class="sub">${sub}</div>` : ''}</div>`;
const chip = (k, v, cls) => `<li class="chip ${cls === 'warn' || cls === 'bad' ? cls : ''}"><div class="k">${k}</div><div class="v ${cls || ''}">${v}</div></li>`;
const unitNum = (v, u) => `${v} <small>${u}</small>`;
const distTile = km => unitNum(num(distV(km || 0), distV(km || 0) < 100 ? 1 : 0), dU());

/* ================================================================== OVERVIEW */
async function overview(refresh) {
  const o = await api('/api/overview');
  S.units = o.units; S.ov = o;
  if (!o.app_url_set && !S.urlSent) { S.urlSent = true; post('/api/settings', { app_url: location.origin }).catch(() => {}); }
  const s = o.s;
  if (!refresh || !$('#ov-battery')) {
    clearMaps();
    main.innerHTML = `
      <header class="head" id="ov-head"></header>
      <div id="ov-banner"></div>
      <section class="row">
        <div class="card grow2" id="ov-battery"></div>
        <div class="card grow1" id="ov-charge"></div>
      </section>
      <section class="card" aria-labelledby="sec" id="ov-security"></section>
      <section class="row">
        <div class="stack grow2" style="min-width:0">
          <div id="ov-week"></div>
          <div class="card flush" id="ov-trips"></div>
        </div>
        <div class="stack grow1">
          <div class="card" id="ov-where"><div class="cardhead"><h2>Where it is</h2><span class="small faint" id="ov-where-sub"></span></div><div class="map small" id="ov-map"></div></div>
          <div class="card" id="ov-tires"></div>
          <div class="card" id="ov-alerts"></div>
        </div>
      </section>`;
  }
  if (!s) {
    $('#ov-head').innerHTML = `<div><p class="eyebrow">Overview</p><h1>Gravitas</h1><p class="muted">Waiting for the first reading from Lucid…</p></div>${statusPill(o.status)}`;
    $('#ov-banner').innerHTML = problemBanner(o.status);
    ['#ov-battery', '#ov-charge', '#ov-security', '#ov-tires', '#ov-alerts', '#ov-trips', '#ov-where'].forEach(id => $(id).classList.add('hidden'));
    return;
  }
  ['#ov-battery', '#ov-charge', '#ov-security', '#ov-tires', '#ov-alerts', '#ov-trips', '#ov-where'].forEach(id => $(id).classList.remove('hidden'));

  const charging = s.charge_state === 'charging';
  const plugged = s.charge_state && !['not_connected', 'unknown'].includes(s.charge_state);
  const doing = o.driving ? 'Driving' : charging ? 'Charging' : plugged ? 'Plugged in' : (s.power === 'sleep' ? 'Asleep' : 'Parked');
  const place = o.place ? (o.place === 'Home' ? 'At Home' : `At ${esc(o.place)}`) : (o.driving ? 'On the road' : 'Location not named');
  $('#ov-head').innerHTML = `<div><p class="eyebrow">Overview</p><h1>${esc(carName(o.car, s))}</h1>
    <p class="muted" style="margin-top:6px">${place} · ${s.locked ? 'Locked' : 'Unlocked'} · ${doing} · ${Date.now() / 1000 - (s.car_ts || s.ts) > 600 ? `Car last reported ${esc(ago(s.car_ts || s.ts))}` : `Updated ${esc(ago(s.car_ts || s.ts))}`}</p></div>
    <div class="inline">${statusPill(o.status)}<a class="btn" href="#/car">${IC.car}Everything about the car</a><button class="ghost" data-act="refresh" aria-label="Check the car now">${IC.refresh}</button></div>`;
  $('#ov-banner').innerHTML = problemBanner(o.status) + (o.home_set ? '' : `<div class="banner" style="margin-top:${o.status.state !== 'ok' ? 12 : 0}px"><span class="warn">${IC.pin}</span><div class="grow"><b>Set your home location</b><p class="small muted">So trips and charging can say "Home" and use your home electricity price. Do it while the car is parked at home.</p></div><button data-act="home-here">Car is at home: use this spot</button></div>`);

  // battery
  const limit = s.limit || 80, fillColor = charging ? 'var(--warn)' : 'var(--accent)';
  let line;
  if (o.driving) line = `${IC.car}Driving · ${spd(s.speed)}${s.batt_kw != null ? ` · ${s.batt_kw < 0 ? `using ${num(-s.batt_kw, 1)} kW` : `regenerating ${num(s.batt_kw, 1)} kW`}` : ''}`;
  else if (charging) {
    const done = s.minutes_left ? ` · reaches ${pct(limit)} around ${clock(Date.now() / 1000 + s.minutes_left * 60)}` : '';
    line = `${IC.bolt}Charging at ${num(s.charge_kw, 1)} kW${s.amps ? ` (${s.amps} A)` : ''}${done}`;
  } else if (plugged) line = `${IC.plug}Plugged in · not charging${s.scheduled && s.scheduled !== 'idle' ? ` (${words(s.scheduled)})` : ''}`;
  else line = s.power === 'sleep' ? `${IC.moon}Parked · the car is asleep` : `${IC.car}Parked · the car is awake`;
  const realMi = s.real_range_km;
  $('#ov-battery').innerHTML = `
    <p class="label">Battery</p>
    <div style="display:flex;flex-wrap:wrap;align-items:baseline;gap:8px 20px">
      <span class="big">${pct(s.soc)}</span>
      <span style="font-size:20px">${dist(s.range_km, 0)} range</span>
      <span class="faint">${num(s.kwh, 1)} of ${kwh(s.cap_kwh, 1)}</span>
    </div>
    <div>
      <div class="meter" role="img" aria-label="Battery ${pct(s.soc)}, charge limit ${pct(limit)}"><div class="fill" style="width:${Math.max(0, Math.min(100, s.soc || 0))}%;background:${fillColor}"></div><div class="mark" style="left:${limit}%"></div></div>
      <div class="meterscale"><span class="end" style="left:0">0%</span><span style="left:${limit}%;transform:translateX(-50%);color:var(--text)">Limit ${pct(limit)}</span><span class="end" style="right:0">100%</span></div>
    </div>
    <p class="status ${charging ? 'warn' : ''}">${line}</p>
    <div class="kv">
      <div><span>Range at your recent driving</span><span>${realMi ? dist(realMi, 0) : '–'}</span></div>
      ${s.range_cold_km >= 1.5 ? `<div><span>Range held back by the cold</span><span>${dist(s.range_cold_km, 0)}</span></div>` : ''}
      <div><span>Your recent efficiency</span><span>${effWh(s.learned_whmi)} <span class="faint small">(Lucid's rating: ${effWh(s.rated_whmi)})</span></span></div>
      <div><span>Battery power now</span><span>${s.batt_kw == null ? '–' : Math.abs(s.batt_kw) < 0.05 ? '0 kW (idle)' : `${num(s.batt_kw, 1)} kW ${s.batt_kw > 0 ? 'in' : 'out'}`}</span></div>
    </div>`;

  // charge card
  const ch = o.charging, lc = o.last_charge;
  if (ch) {
    $('#ov-charge').innerHTML = `<p class="label">Charging now</p>
      <div><div class="num" style="font-size:34px;font-weight:600;line-height:1.1">+${num(ch.added, 1)} kWh</div><div class="muted" style="margin-top:4px">${ch.at_home ? 'Home' : 'Public'} · since ${clock(ch.start_ts)}</div></div>
      <div class="kv"><div><span>Battery</span><span>${pct(ch.start_soc)} → ${pct(s.soc)}</span></div>
      <div><span>Cost so far</span><span>${money(ch.cost)}</span></div>
      <div><span>Fastest rate</span><span>${num(ch.max_kw, 1)} kW</span></div></div>
      <a href="#/charging" style="margin-top:auto;font-weight:500">All charging →</a>`;
  } else if (lc) {
    const rate = lc.at_home ? (o.tou ? 'your home prices' : cents(o.home_rate)) : 'public estimate';
    $('#ov-charge').innerHTML = `<p class="label">Last charge</p>
      <div><div class="num" style="font-size:34px;font-weight:600;line-height:1.1">+${num(lc.added_kwh, 1)} kWh</div><div class="muted" style="margin-top:4px">${esc(lc.place || 'Unnamed place')} · ${esc(dayName(lc.start_ts))}, ${esc(span(lc.start_ts, lc.end_ts))}</div></div>
      <div class="kv"><div><span>Battery</span><span>${pct(lc.start_soc)} → ${pct(lc.end_soc)}</span></div>
      <div><span>Cost</span><span>${money(chargeCost(lc))}${lc.cost_manual == null ? ` at ${esc(rate)}` : ''}</span></div>
      <div><span>Fastest rate</span><span>${num(lc.max_kw, 1)} kW${lc.amps ? ` · ${lc.amps} A` : ''}</span></div></div>
      <a href="#/charging" style="margin-top:auto;font-weight:500">All charging →</a>`;
  } else {
    $('#ov-charge').innerHTML = `<p class="label">Charging</p><p class="muted">No charging sessions recorded yet. They appear here as soon as the car starts charging.</p><a href="#/charging" style="margin-top:auto;font-weight:500">Charging →</a>`;
  }

  // security
  const alarmBad = ['pre_alarm', 'tilt', 'shock', 'intrusion', 'panic_mode'].includes(s.alarm);
  const alarm = alarmBad ? chip('Alarm', `Triggered: ${esc(words(s.alarm))}`, 'bad') : s.alarm === 'armed' ? chip('Alarm', 'Armed', 'good') : chip('Alarm', esc(cap(words(s.alarm || 'unknown'))), 'warn');
  const openList = (s.open || []).map(words);
  const paused = (s.sentry_paused || []);
  const sentry = paused.length ? `Paused: ${paused.join(', ')}` : s.sentry_active ? 'Recording' : s.sentry === 'idle' || !s.sentry ? 'Ready' : cap(words(s.sentry));
  const keepOn = ['enabled', 'pet_mode_on'].includes(s.keep_climate);
  const usb = s.sentry_usb === 'connected' ? ' · USB drive in' : s.sentry_usb === 'not_connected' ? ' · no USB drive' : '';
  const occ = s.living === 'disabled' ? chip('Occupant detection', 'Off in car settings', 'warn')
    : (['level_1_warning', 'level_2_warning', 'level_3_warning'].includes(s.living) || ['stage_1', 'stage_2', 'stage_3'].includes(s.occupant)) ? chip('Occupant detection', 'Warning: someone inside?', 'bad')
    : chip('Occupant detection', 'On', 'good');
  $('#ov-security').innerHTML = `<div class="cardhead"><h2 id="sec">Security</h2><span class="small faint">Read from the car, never changed by this app · <a href="#/3d">See it in 3D →</a></span></div>
    <ul class="chips">
      ${s.locked ? chip('Doors', 'Locked', 'good') : chip('Doors', 'Unlocked', 'warn')}
      ${alarm}
      ${openList.length ? chip('Doors &amp; windows', esc(cap(openList.join(', ')) + ' open'), 'warn') : chip('Doors &amp; windows', 'All closed', 'good')}
      ${chip('Sentry', esc(sentry + usb), s.sentry_usb === 'not_connected' || paused.some(p => p.startsWith('USB')) ? 'warn' : 'good')}
      ${(s.lights_on || []).length ? chip('Lights', esc(cap(s.lights_on.join(' and ')) + ' on'), 'warn') : ''}
      ${occ}
      ${s.keyfob_low ? chip('Key fob', 'Battery low', 'warn') : ''}
    </ul>
    <ul class="chips tight">
      ${chip('Inside', temp(s.inside_c))}${chip('Outside', temp(s.outside_c))}
      ${keepOn ? chip(s.keep_climate === 'pet_mode_on' ? 'Pet mode' : 'Keep Climate', s.climate_limited ? 'On, but limited' : 'On', s.climate_limited ? 'warn' : 'good') : ''}
      ${chip('Climate', esc(s.hvac === 'off' || !s.hvac ? 'Off' : cap(words(s.hvac))) + (Object.keys(s.seats || {}).length ? `<div class="small faint">${esc(Object.entries(s.seats).map(([k, v]) => `${k}: ${v}`).join('; '))}</div>` : ''))}
      ${chip('Ride height', esc(cap(words(s.ride_height || 'unknown'))))}${chip('Drive mode', esc(cap(words(s.drive_mode || 'unknown'))))}
      ${s.sw_update ? chip('Software', esc(`${s.sw} · update ${s.sw_available || ''} ready`), 'warn') : chip('Software', esc(s.sw || '–'))}
      ${chip('Connection', esc([s.wifi === 'connected' ? 'Wi-Fi' : '', s.lte === 'connected' ? 'LTE' : ''].filter(Boolean).join(' + ') || 'Offline'))}
    </ul>`;

  // week
  const w = o.week;
  $('#ov-week').innerHTML = `<h2 style="margin-bottom:12px">Last 7 days</h2><div class="tiles">
    ${tile('Distance', distTile(w.km))}${tile('Trips', num(w.count))}${tile('Driving time', dur(w.secs))}
    ${tile('Efficiency', effV(w.kwh_km, w.kwh) ? unitNum(num(effV(w.kwh_km, w.kwh), 1), effU()) : '–', '', 'accent')}
    ${tile('Energy used', unitNum(num(w.kwh, 1), 'kWh'))}${tile('Charging cost', money(w.charge_cost))}</div>`;

  // trips
  $('#ov-trips').innerHTML = `<div class="cardhead" style="padding-bottom:8px"><h2>Recent trips</h2><a href="#/trips" style="font-weight:500">All trips →</a></div>
    ${o.trips.length ? `<div class="scroll"><table class="t" style="min-width:520px"><thead><tr><th scope="col">When</th><th scope="col">Route</th><th scope="col" class="r">Distance</th><th scope="col" class="r hide-s">Time</th><th scope="col" class="r">Efficiency</th></tr></thead><tbody>
    ${o.trips.map(t => `<tr class="link" data-href="#/trips/${t.id}"><td class="muted">${esc(when(t.start_ts))}</td><th scope="row" class="wrap"><a href="#/trips/${t.id}" style="color:inherit;text-decoration:none">${route(t)}</a></th><td class="r">${dist(tripKm(t))}</td><td class="r hide-s">${dur(t.end_ts - t.start_ts)}</td><td class="r accent">${eff(tripKm(t), tripKwh(t))}</td></tr>`).join('')}
    </tbody></table></div>` : '<p class="empty" style="padding:8px 14px 18px">No trips yet. They are recorded automatically while you drive.</p>'}`;

  // tires
  const tires = s.tires || {};
  const tireChip = (k, v) => `<li class="chip"><div class="k">${k}</div><div class="v num" style="font-size:22px">${press(v)}</div></li>`;
  $('#ov-tires').innerHTML = `<div class="cardhead"><h2>Tires</h2><span class="small faint">${pU()}</span></div>
    <ul class="chips">${tireChip('Front left', tires.fl)}${tireChip('Front right', tires.fr)}${tireChip('Rear left', tires.rl)}${tireChip('Rear right', tires.rr)}</ul>
    ${(s.tire_warn || []).length ? `<p class="bad small">The car reports a tire warning.</p>` : ''}`;

  // alerts
  $('#ov-alerts').innerHTML = `<div class="cardhead"><h2>Recent alerts</h2><a href="#/alerts" style="font-weight:500">Alerts →</a></div>${alertList(o.alerts)}`;

  // map
  const mapEl = $('#ov-map');
  if (s.lat != null && window.L) {
    $('#ov-where-sub').textContent = o.place || '';
    if (!S.ovMap || !mapEl._leaflet_id) {
      S.ovMap = makeMap(mapEl);
      S.ovMarker = L.marker([s.lat, s.lon], { icon: pinIcon('#5E9EFF'), keyboard: false }).addTo(S.ovMap);
      S.ovMap.setView([s.lat, s.lon], 15);
    } else {
      S.ovMarker.setLatLng([s.lat, s.lon]);
      if (o.driving) S.ovMap.panTo([s.lat, s.lon]);
    }
  } else if (!window.L) {
    mapEl.innerHTML = '<p class="empty" style="padding:16px">The map couldn\'t load.</p>';
  } else {
    mapEl.innerHTML = '<p class="empty" style="padding:16px">No location reported yet.</p>';
  }
}

/* ================================================================== TRIPS */
const RANGES = [['week', 'Week'], ['month', 'Month'], ['year', 'Year'], ['all', 'All']];
async function trips(params) {
  const range = S.tripRange || 'week';
  const data = await api(`/api/trips?range=${range}`);
  S.units = data.units; S.trips = data;
  let list = data.trips;
  const selected = params[0] ? +params[0] : (list[0] && list[0].id);
  const st = data.stats;
  const heading = { week: 'Last 7 days', month: new Date().toLocaleDateString('en-US', { month: 'long', year: 'numeric' }), year: String(new Date().getFullYear()), all: 'All trips' }[range];
  clearMaps();
  main.innerHTML = `
    <header class="head"><div><p class="eyebrow">Trips</p><h1>${esc(heading)}</h1><p class="muted" style="margin-top:6px">Every drive is recorded while you drive. Nothing to start or stop.</p></div>
      <div class="inline"><div class="seg" role="group" aria-label="Time range">${RANGES.map(([k, l]) => `<button aria-pressed="${k === range}" data-act="range" data-range="${k}">${l}</button>`).join('')}</div>
      <a class="btn" href="/api/export/trips.csv" download>${IC.down}CSV</a></div></header>
    ${data.driving ? `<div class="banner"><span class="accent">${IC.car}</span><div class="grow"><b>Driving now</b><p class="small muted">${dist(data.driving.km)} so far since ${clock(data.driving.start_ts)}. The trip appears here when you park.</p></div></div>` : ''}
    <div class="tiles">${tile('Trips', num(st.count))}${tile('Distance', distTile(st.km))}${tile('Driving time', dur(st.secs))}
      ${tile('Efficiency', effV(st.kwh_km, st.kwh) ? unitNum(num(effV(st.kwh_km, st.kwh), 1), effU()) : '–', '', 'accent')}${tile('Energy used', unitNum(num(st.kwh, 1), 'kWh'))}${tile('Cost', money(st.cost), 'at your home price')}</div>
    <section class="row">
      <div class="card flush grow3" id="trip-list"></div>
      <div class="card grow2" id="trip-detail" style="min-width:300px"></div>
    </section>`;
  const drawList = () => {
    $('#trip-list').innerHTML = list.length ? `<div class="scroll"><table class="t" style="min-width:520px"><thead><tr><th scope="col">When</th><th scope="col">Route</th><th scope="col" class="r">Distance</th><th scope="col" class="r hide-s">Time</th><th scope="col" class="r">Efficiency</th></tr></thead><tbody>
      ${list.map(t => `<tr class="link ${t.id === selected ? 'sel' : ''}" data-href="#/trips/${t.id}"><td class="muted">${esc(when(t.start_ts))}</td><th scope="row" class="wrap"><a href="#/trips/${t.id}" style="color:inherit;text-decoration:none" ${t.id === selected ? 'aria-current="true"' : ''}>${route(t)}</a></th><td class="r">${dist(tripKm(t))}</td><td class="r hide-s">${dur(t.end_ts - t.start_ts)}</td><td class="r accent">${eff(tripKm(t), tripKwh(t))}</td></tr>`).join('')}
      </tbody></table></div>${data.more ? '<div style="padding:10px 14px"><button data-act="more-trips">Show more trips</button></div>' : ''}`
      : `<p class="empty" style="padding:8px 14px 18px">No trips in this period yet.</p>`;
  };
  drawList();
  S.moreTrips = async () => {
    const more = await api(`/api/trips?range=${range}&offset=${list.length}`);
    list = list.concat(more.trips); data.more = more.more; drawList();
  };
  if (selected) await tripDetail(selected); else $('#trip-detail').classList.add('hidden');
}

async function tripDetail(id) {
  const el = $('#trip-detail');
  const d = await api(`/api/trips/${id}`);
  const t = d.trip, pts = d.points, km = tripKm(t), used = tripKwh(t), secs = t.end_ts - t.start_ts;
  const elev = pts.map(p => p.elev).filter(v => v != null);
  el.innerHTML = `
    <div><h2>${route(t)}</h2><p class="muted small" style="margin-top:4px">${esc(dayName(t.start_ts))} · ${esc(span(t.start_ts, t.end_ts))}</p></div>
    <div class="map" id="trip-map"></div>
    <div class="tiles sm">
      ${tile('Distance', dist(km))}${tile('Average speed', spd(secs > 0 ? km / (secs / 3600) : null))}${tile('Top speed', spd(t.max_speed), 'highest seen by the app')}
      ${tile('Energy used', used != null ? kwh(used, 1) : '–')}${tile('Efficiency', eff(km, used), '', 'accent')}${tile('Battery', `${pct(t.start_soc)} → ${pct(t.end_soc)}`)}
      ${tile('Cost', money(t.cost))}${tile('Outside', temp(t.outside))}${tile('Peak power', t.peak_kw ? `${num(t.peak_kw)} kW` : '–')}
      ${tile('Drive modes', esc((t.modes || '').split(',').filter(Boolean).map(m => cap(words(m))).join(', ') || '–'))}
      ${elev.length > 1 ? tile('Climb', us() ? `${num((Math.max(...elev) - Math.min(...elev)) * 3.281)} ft` : `${num(Math.max(...elev) - Math.min(...elev))} m`, 'highest minus lowest point') : ''}
    </div>
    <div><h3 style="margin-bottom:6px">Speed <span class="faint" style="font-weight:500">(${us() ? 'mph' : 'km/h'})</span></h3><div class="chart" data-chart="speed"></div></div>
    <div><h3 style="margin-bottom:6px">Battery power <span class="faint" style="font-weight:500">(kW)</span></h3><p class="small faint" style="margin-bottom:4px">Below zero is power used; above zero is energy recovered when slowing down.</p><div class="chart" data-chart="power"></div></div>
    ${tableView(['Time', `Speed (${us() ? 'mph' : 'km/h'})`, 'Battery power (kW)', 'Battery (%)'], pts.map(p => [clock(p.ts), num(speedV(p.speed || 0)), p.batt_kw == null ? '–' : num(p.batt_kw, 1), num(p.soc, 1)]))}
    <div class="inline small"><span class="faint">Name these places:</span>
      ${t.start_lat != null ? `<button class="ghost" data-act="name-place" data-lat="${t.start_lat}" data-lon="${t.start_lon}" data-current="${esc(t.start_place || '')}">Start: ${esc(t.start_place || 'Unnamed')}</button>` : ''}
      ${t.end_lat != null ? `<button class="ghost" data-act="name-place" data-lat="${t.end_lat}" data-lon="${t.end_lon}" data-current="${esc(t.end_place || '')}">End: ${esc(t.end_place || 'Unnamed')}</button>` : ''}</div>
    <div><button class="ghost small" data-act="delete-trip" data-id="${t.id}">Delete this trip</button></div>`;
  S.charts.speed = c => lineChart(c, pts.map(p => ({ x: p.ts, y: speedV(p.speed || 0), tip: `<b>${spd(p.speed || 0)}</b><div class="small faint">${clock(p.ts)}</div>` })), { xTime: true, yMin: 0, label: 'Speed during the trip', height: 150 });
  S.charts.power = c => lineChart(c, pts.filter(p => p.batt_kw != null).map(p => ({ x: p.ts, y: p.batt_kw, tip: `<b>${num(p.batt_kw, 1)} kW</b><div class="small faint">${clock(p.ts)}</div>` })), { xTime: true, label: 'Battery power during the trip', height: 150, areaBase: 0, refs: [{ y: 0, label: '0 kW' }] });
  mountCharts();
  const mapEl = $('#trip-map');
  const line = [[t.start_lat, t.start_lon], ...pts.map(p => [p.lat, p.lon]), [t.end_lat, t.end_lon]].filter(p => p[0] != null);
  if (!line.length) { mapEl.innerHTML = '<p class="empty" style="padding:16px">No GPS points for this trip.</p>'; return; }
  const map = makeMap(mapEl);
  if (!map) return;
  L.polyline(line, { color: '#5E9EFF', weight: 4, opacity: .9 }).addTo(map);
  L.marker(line[0], { icon: pinIcon('#5CC99A'), title: 'Start' }).addTo(map);
  L.marker(line[line.length - 1], { icon: pinIcon('#F1EFEA'), title: 'End' }).addTo(map);
  map.fitBounds(L.latLngBounds(line), { padding: [24, 24], maxZoom: 16 });
}

/* ================================================================== CHARGING */
async function charging(params) {
  const month = S.chargeMonth || '';
  const d = await api(`/api/charging${month ? `?month=${month}` : ''}`);
  S.units = d.units;
  const st = d.stats, monthName = new Date(d.month + '-15').toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
  const selected = params[0] ? +params[0] : (d.sessions[0] && d.sessions[0].id);
  const homeShare = st.kwh ? Math.round(st.home_kwh / st.kwh * 100) : 0;
  const ea = d.ea_plan, payment = d.payment;
  const vendor = v => ({ electrify_america: 'Electrify America', tesla: 'Tesla Supercharger' }[v] || cap(words(v)));
  clearMaps();
  main.innerHTML = `
    <header class="head"><div><p class="eyebrow">Charging</p><h1>${esc(monthName)}</h1>
      <p class="muted" style="margin-top:6px">Home sessions use your price of ${d.tou ? 'your peak and off-peak rates' : cents(d.home_rate)}. Public sessions use ${money(d.public_rate)}/kWh unless you type the real cost.</p></div>
      <div class="inline"><label class="small faint" for="month">Month</label><select id="month" data-act="month" style="width:auto">${d.months.map(m => `<option value="${m}" ${m === d.month ? 'selected' : ''}>${esc(new Date(m + '-15').toLocaleDateString('en-US', { month: 'long', year: 'numeric' }))}</option>`).join('')}</select>
      <a class="btn" href="/api/export/charges.csv" download>${IC.down}CSV</a></div></header>
    ${d.now ? `<div class="banner"><span class="warn">${IC.bolt}</span><div class="grow"><b>Charging now</b><p class="small muted">+${num(d.now.added, 1)} kWh since ${clock(d.now.start_ts)} · about ${money(d.now.cost)} so far</p></div></div>` : ''}
    ${d.home_set ? '' : `<div class="banner"><span class="warn">${IC.pin}</span><div class="grow"><b>Home isn't set yet</b><p class="small muted">Until it is, every session counts as public. Set it in Settings, or from the Overview while the car is at home.</p></div><a class="btn" href="#/settings">Settings</a></div>`}
    <div class="tiles">${tile('Sessions', num(st.count))}${tile('Energy added', unitNum(num(st.kwh, 1), 'kWh'))}${tile('Total cost', money(st.cost))}
      <div class="tile" style="flex:2 1 260px"><div class="k">Where you charged</div><div class="v" style="font-size:18px">Home ${homeShare}% · Public ${st.kwh ? 100 - homeShare : 0}%</div>
      <div style="display:flex;gap:2px;height:8px;margin:8px 0 6px">${st.home_kwh ? `<div style="flex:${st.home_kwh};background:var(--s1);border-radius:4px"></div>` : ''}${st.public_kwh ? `<div style="flex:${st.public_kwh};background:var(--s2);border-radius:4px"></div>` : ''}${!st.kwh ? '<div style="flex:1;background:var(--line);border-radius:4px"></div>' : ''}</div>
      <div class="sub">Home ${money(st.home_cost)} for ${kwh(st.home_kwh, 0)} · Public ${money(st.public_cost)} for ${kwh(st.public_kwh, 0)}</div></div></div>
    <section class="row">
      <div class="card grow3"><div class="cardhead"><h2>Energy added by day</h2><div class="legend"><span><i style="background:var(--s1)"></i>Home</span><span><i style="background:var(--s2)"></i>Public</span></div></div>
        <div class="chart" data-chart="days"></div>
        ${tableView(['Day', 'Home (kWh)', 'Public (kWh)'], d.by_day.filter(x => x.home || x.public).map(x => [String(x.day), num(x.home, 1), num(x.public, 1)]))}</div>
      <div class="card grow1"><h2>Charging accounts</h2>
        <ul class="alerts">
          ${(d.accounts || []).map(a => `<li><span class="ic">${IC.bolt}</span><div><b style="font-weight:600">${esc(vendor(a.vendor))}</b><div class="small muted">${a.vendor === 'electrify_america' && ea && ea.end ? `Plan active until ${esc(new Date(ea.end * 1000).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }))}${d.ea_pnc === 'enable' ? ' · Plug &amp; Charge on' : ''}` : esc(cap(words(a.status)))}</div></div></li>`).join('') || '<li class="empty">None on the account.</li>'}
        </ul>
        ${payment && payment.payment_on_file === false ? `<div class="chip warn" style="list-style:none"><div class="v warn">No payment method on file</div><div class="small muted">Worth checking in the Lucid app before a road trip</div></div>` : ''}
      </div>
    </section>
    <section class="card flush"><div class="cardhead" style="padding-bottom:8px"><h2>Sessions</h2></div>
      ${d.sessions.length ? `<div class="scroll"><table class="t" style="min-width:640px"><thead><tr><th scope="col">Started</th><th scope="col">Where</th><th scope="col" class="r">Added</th><th scope="col" class="r">Battery</th><th scope="col" class="r hide-s">Time</th><th scope="col" class="r hide-s">Fastest</th><th scope="col" class="r">Cost</th></tr></thead><tbody>
      ${d.sessions.map(c => `<tr class="link ${c.id === selected ? 'sel' : ''}" data-href="#/charging/${c.id}"><td class="muted">${esc(when(c.start_ts))}</td><th scope="row" class="wrap">${esc(c.place || (c.at_home ? 'Home' : 'Unnamed place'))}${c.energy_type === 'dc' ? ' <span class="pill" style="padding:2px 8px">Fast</span>' : ''}${!c.end_ts ? ' <span class="warn small">Charging now</span>' : ''}</th>
        <td class="r">+${kwh(c.added_kwh, 1)}</td><td class="r">${pct(c.start_soc)} → ${pct(c.end_soc)}</td><td class="r hide-s">${c.end_ts ? dur(c.end_ts - c.start_ts) : '–'}</td><td class="r hide-s">${c.max_kw ? num(c.max_kw, 1) + ' kW' : '–'}</td>
        <td class="r">${money(chargeCost(c))} <button class="ghost small" data-act="edit-cost" data-id="${c.id}" data-cost="${chargeCost(c) ?? ''}" aria-label="Change the cost of this session">Edit</button></td></tr>`).join('')}
      </tbody></table></div>` : '<p class="empty" style="padding:8px 14px 18px">No sessions this month.</p>'}
    </section>
    <section class="card ${selected ? '' : 'hidden'}" id="charge-detail"></section>`;
  S.charts.days = c => barChart(c, d.by_day.map(x => ({ label: String(x.day), values: [x.home, x.public] })), [{ name: 'Home', color: 'var(--s1)' }, { name: 'Public', color: 'var(--s2)' }], { yFmt: v => `${num(v)} kWh`, label: 'Energy added by day', empty: 'No charging this month yet.', minMax: 10 });
  mountCharts();
  if (selected) await chargeDetail(selected);
}

async function chargeDetail(id) {
  const d = await api(`/api/charges/${id}`), c = d.charge;
  const curve = d.curve.filter(p => p.charge_kw != null);
  $('#charge-detail').innerHTML = `<div class="cardhead"><div><h2>${esc(c.place || (c.at_home ? 'Home' : 'Unnamed place'))} · ${esc(dayName(c.start_ts))}</h2><p class="small muted" style="margin-top:4px">${esc(span(c.start_ts, c.end_ts))}${c.end_reason ? ` · ${esc({ limit: 'reached the limit', unplugged: 'unplugged', stopped: 'stopped before the limit', error: 'ended with an error' }[c.end_reason] || '')}` : ''}</p></div></div>
    <div class="tiles sm">${tile('Added', kwh(c.added_kwh, 1), c.rate_note ? esc(c.rate_note) : '')}${tile('Battery', `${pct(c.start_soc)} → ${pct(c.end_soc)}`)}${tile('Fastest', c.max_kw ? `${num(c.max_kw, 1)} kW` : '–', c.amps ? `${c.amps} A limit` : '')}${tile('Cost', money(chargeCost(c)), c.cost_manual != null ? 'typed in' : 'estimate')}</div>
    <div><h3 style="margin-bottom:6px">Charging power <span class="faint" style="font-weight:500">(kW)</span></h3><div class="chart" data-chart="curve"></div></div>
    ${tableView(['Time', 'Power (kW)', 'Battery (%)'], curve.map(p => [clock(p.ts), num(p.charge_kw, 1), num(p.soc, 1)]))}`;
  S.charts.curve = el => lineChart(el, curve.map(p => ({ x: p.ts, y: p.charge_kw, tip: `<b>${num(p.charge_kw, 1)} kW</b><div class="small faint">${clock(p.ts)} · battery ${pct(p.soc)}</div>` })), { xTime: true, yMin: 0, label: 'Charging power', height: 160, empty: 'The power curve appears for sessions recorded by this app.' });
  mountCharts();
}

/* ================================================================== HEALTH */
async function health() {
  const d = await api('/api/health');
  S.units = d.units;
  const s = d.s || {}, daily = d.daily, sw = d.software || [];
  const dayTs = day => new Date(day + 'T12:00:00').getTime() / 1000;
  const last30 = daily.filter(r => dayTs(r.day) > Date.now() / 1000 - 31 * 86400);
  const tireRow = (key, label) => `<div class="tile" style="flex:1 1 200px"><div class="k">${label}</div><div class="v">${press(s.tires && s.tires[key])} <small>${pU()}</small></div><div class="chart" data-chart="tire-${key}"></div></div>`;
  clearMaps();
  main.innerHTML = `
    <header class="head"><div><p class="eyebrow">Health &amp; trends</p><h1>Battery, tires and software</h1><p class="muted" style="margin-top:6px">A daily record from the car. The charts fill in as the days go by.</p></div></header>
    <div class="tiles">${tile('Battery health', pct(s.health), "Lucid's own reading")}${tile('Usable capacity', kwh(s.cap_kwh, 1))}${tile('Odometer', dist(s.odo, 0))}
      ${tile('Battery cells', s.cell_min != null ? `${num(tempV(s.cell_min))}–${temp(s.cell_max)}` : '–')}${tile('Software', esc(s.sw || '–'), s.sw_update ? `Update ${esc(s.sw_available || '')} ready` : 'Up to date', s.sw_update ? 'warn' : '')}</div>
    <section class="row">
      <div class="card grow1"><div class="cardhead"><h2>Battery health</h2><span class="small faint">Saved once a day</span></div><div class="chart" data-chart="health"></div>
        ${tableView(['Day', 'Health (%)', 'Capacity (kWh)'], daily.map(r => [r.day, num(r.health, 1), num(r.cap_kwh, 1)]))}</div>
      <div class="card grow1"><div class="cardhead"><h2>Your efficiency</h2><span class="small faint">The car's running average of your driving</span></div><div class="chart" data-chart="learned"></div>
        ${tableView(['Day', effU()], daily.filter(r => r.learned_whmi).map(r => [r.day, effWh(r.learned_whmi)]))}</div>
    </section>
    <section class="card"><div class="cardhead"><h2>Efficiency by month</h2><span class="small faint">${effU()} from your trips · cold weather pulls it down</span></div><div class="chart" data-chart="monthly"></div>
      ${tableView(['Month', 'Distance', 'Energy', 'Efficiency', 'Avg outside'], d.monthly.map(m => [m.month, dist(m.km, 0), kwh(m.kwh, 1), eff(m.km, m.kwh), temp(m.outside)]))}</section>
    <section class="card"><div class="cardhead"><h2>Tire pressure</h2><span class="small faint">Last 30 days, ${pU()}</span></div>
      <div class="tiles">${tireRow('fl', 'Front left')}${tireRow('fr', 'Front right')}${tireRow('rl', 'Rear left')}${tireRow('rr', 'Rear right')}</div>
      <p class="small muted">Pressure drops about 1 psi for every 10°F colder, so cold mornings read lower.</p></section>
    <section class="card"><h2>Software updates</h2>
      ${sw.length ? `<ul class="alerts">${sw.map(v => `<li><span class="ic">${IC.down}</span><div style="flex:1"><div style="display:flex;justify-content:space-between;gap:8px"><b style="font-weight:600">${esc(v.version)}</b><span class="small faint">${v.ts ? esc(D(v.ts).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })) : ''}</span></div>
        <a class="small" href="/api/release-notes?version=${encodeURIComponent(v.version)}" target="_blank" rel="noopener">Release notes →</a></div></li>`).join('')}</ul>` : '<p class="empty">The update history loads after the first successful check.</p>'}</section>`;
  const dayFmt = r => D(dayTs(r.day)).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
  S.charts.health = el => lineChart(el, daily.filter(r => r.health).map(r => ({ x: dayTs(r.day), y: r.health, tip: `<b>${num(r.health, 1)}%</b><div class="small faint">${dayFmt(r)} · ${kwh(r.cap_kwh, 1)} usable</div>` })), { xTime: true, yMin: Math.min(90, ...daily.filter(r => r.health).map(r => Math.floor(r.health - 1))), yMax: 100, yFmt: v => `${num(v)}%`, label: 'Battery health by day', empty: 'Health is saved once a day; the line starts after the second day.' });
  S.charts.learned = el => lineChart(el, daily.filter(r => r.learned_whmi).map(r => ({ x: dayTs(r.day), y: us() ? 1000 / r.learned_whmi : r.learned_whmi / KM / 10, tip: `<b>${effWh(r.learned_whmi)}</b><div class="small faint">${dayFmt(r)}</div>` })), { xTime: true, yFmt: v => num(v, 1), label: 'Your efficiency by day', empty: 'The line starts after the second day.', refs: s.rated_whmi ? [{ y: us() ? 1000 / s.rated_whmi : s.rated_whmi / KM / 10, label: `Lucid's rating ${effWh(s.rated_whmi)}` }] : [] });
  S.charts.monthly = el => barChart(el, d.monthly.map(m => ({ label: D(dayTs(m.month + '-15')).toLocaleDateString('en-US', { month: 'short' }), values: [effV(m.km, m.kwh) || 0], tip: `<b>${eff(m.km, m.kwh)}</b><div class="small faint">${esc(m.month)} · ${dist(m.km, 0)} · avg ${temp(m.outside)}</div>` })), [{ name: 'Efficiency', color: 'var(--s1)' }], { yFmt: v => num(v, 1), capLabels: true, label: 'Efficiency by month', empty: 'Appears after your first trips.' });
  for (const k of ['fl', 'fr', 'rl', 'rr']) S.charts[`tire-${k}`] = el => lineChart(el, last30.filter(r => r[k]).map(r => ({ x: dayTs(r.day), y: pressV(r[k]), tip: `<b>${press(r[k])} ${pU()}</b><div class="small faint">${dayFmt(r)} · low ${temp(r.outside_min)}</div>` })), { xTime: true, height: 110, label: `Tire pressure, ${k}`, empty: 'Fills in over the coming days.' });
  mountCharts();
}


/* ================================================================== CAR: status, every field, raw data */
const PERSONAL_KEYS = new Set(['vin', 'latitude', 'longitude', 'email', 'first_name', 'last_name', 'username', 'uid', 'ema_id',
  'vehicle_id', 'nickname', 'address', 'postal_code', 'auth_id', 'door_plate', 'primary_user_id', 'event_id', 'hmi_event_id',
  'evse_id', 'plan_id', 'coordinates', 'event_geo_location']);
const hidePersonal = () => { try { return localStorage.getItem('gv-hide-personal') === '1'; } catch (e) { return !!S.hidePersonal; } };
function setHidePersonal(on) { S.hidePersonal = on; try { localStorage.setItem('gv-hide-personal', on ? '1' : '0'); } catch (e) { /* in memory only */ } }
const MASK = '•••';

function fieldValue(f, plain) {
  const wrap = h => plain ? h.replace(/<[^>]+>/g, '') : h;
  if (!f.reported) return wrap('<span class="faint">Not reported</span>');
  if (f.personal && hidePersonal()) return wrap(`<span class="faint">${MASK}</span>`);
  const v = f.value;
  if (f.kind === 'enum') return esc(f.text);
  if (f.kind === 'bool') return v ? 'Yes' : 'No';
  if (f.kind === 'text') return esc(Array.isArray(v) ? (f.text || '') : v);
  switch (f.unit) {
    case 'km': return dist(v, 1);
    case 'mi': return dist(v * KM, 1);
    case 'mph': return us() ? `${num(v)} mi per hour` : `${num(v * KM)} km per hour`;
    case 'kmh': return spd(v);
    case 'bar': return `${press(v)} ${pU()}`;
    case 'c': return temp(v);
    case 'pct': return `${num(v, v % 1 ? 1 : 0)}%`;
    case 'kwh': return kwh(v, 1);
    case 'kw': return `${num(v, 1)} kW`;
    case 'wh': return v >= 1000 ? kwh(v / 1000, 1) : `${num(v)} Wh`;
    case 'whmi': return effWh(v);
    case 'amps': return `${num(v)} A`;
    case 'min': return dur(v * 60);
    case 'dbm': return `${num(v)} dBm`;
    case 'cm': return us() ? `${num(v / 30.48)} ft` : `${num(v / 100, 1)} m`;
    case 'deg': return `${num(v, /itude$/.test(f.path) ? 5 : 0)}°`;
    case 'time': { const ts = v > 1e12 ? v / 1000 : v; return ts > 1e9 ? esc(when(ts)) : esc(String(v)); }
  }
  return esc(typeof v === 'number' ? num(v, Number.isInteger(v) ? 0 : 3) : String(v));
}
function fieldTone(f) {
  if (!f.reported || f.kind !== 'enum') return '';
  const t = (f.text || '').toLowerCase();
  if (/(warn|critical|fault|low_charge|battery_health$)/.test(f.path) && /^(on|active|present|yes)/.test(t)) return 'warn';
  if (/(^|\s)(open|ajar|unlocked|triggered|alarm|close error|failed|fault|error|low)(\s|$)/.test(t) && !/no fault|not |normal|off/.test(t)) return 'warn';
  return '';
}
function carTitle(fields) {
  const get = p => (fields.find(f => f.path === p && f.reported) || {});
  const nick = get('config.nickname').value;
  if (nick && !hidePersonal()) return nick;
  const model = get('config.model').text, variant = get('config.variant').text;
  return `Lucid ${model || 'car'}${variant ? ' ' + variant : ''}`;
}
function carHead(d, tab) {
  const fields = d.fields || [];
  const tabs = [['status', 'Status'], ['all', 'All fields'], ['raw', 'Raw data']];
  return `<header class="head"><div><p class="eyebrow">Car</p><h1>${esc(fields.length ? carTitle(fields) : 'Your car')}</h1>
      <p class="muted" style="margin-top:6px">${d.car_ts ? `As the car last reported it, ${esc(ago(d.car_ts))}` : 'Waiting for the first reading'}${d.ts ? ` · checked ${esc(ago(d.ts))}` : ''}</p></div>
    <div class="inline"><span class="small muted" id="lbl-hide">Hide personal details</span><button class="switch" role="switch" aria-checked="${hidePersonal()}" aria-labelledby="lbl-hide" data-act="hide-personal"></button>
      <button class="ghost" data-act="refresh" aria-label="Check the car now">${IC.refresh}</button></div></header>
    <nav class="seg" aria-label="Car views">${tabs.map(([k, label]) => `<a href="#/car${k === 'status' ? '' : '/' + k}" class="segl" aria-current="${tab === k ? 'page' : 'false'}">${label}</a>`).join('')}</nav>`;
}

async function car(params) {
  const tab = params[0] || 'status';
  if (tab === 'raw') return carRaw(params[1]);
  if (tab === '3d') { location.hash = '#/3d'; return; }   // old link
  const d = await api('/api/car');
  S.units = d.units; S.car = d;
  if (!d.fields.length) {
    main.innerHTML = carHead(d, tab) + problemBanner(d.status) + `<section class="card"><p class="empty">Nothing yet. The Car page fills in after the first successful check.</p></section>`;
    return;
  }
  main.innerHTML = carHead(d, tab) + (tab === 'all' ? carAllShell(d) : carStatus(d));
  if (tab === 'all') carAllList();
}

/* ================================================================== 3D VIEW */
async function view3d() {
  const o = await api('/api/overview');
  S.units = o.units; S.ov = o;
  const s = o.s;
  main.innerHTML = `<header class="head"><div><p class="eyebrow">3D view</p><h1>${esc(carName(o.car, s))}</h1>
      <p class="muted" style="margin-top:6px">${s && s.car_ts ? `As the car last reported it, ${esc(ago(s.car_ts))}` : 'Waiting for the first reading'}</p></div>
    <button class="ghost" data-act="refresh" aria-label="Check the car now">${IC.refresh}</button></header>` + (s
    ? `<section class="card c3-card" aria-label="3D view of your car"><div id="c3-mount"></div></section>`
    : problemBanner(o.status) + `<section class="card"><p class="empty">The 3D view appears after the first successful check.</p></section>`);
  if (!s) return;
  showCar3d(o);
  S.c3timer = setInterval(async () => {
    if (document.hidden || !S.car3d) return;
    try { const n = await api('/api/overview'); S.ov = n; S.car3d.update(n.s, n.car); } catch (e) { /* try again next time */ }
  }, 30000);
}

function carStatus(d) {
  const by = {};
  d.fields.forEach(f => (by[f.section] = by[f.section] || []).push(f));
  const cards = d.sections.filter(sec => by[sec]).map(sec => {
    const all = by[sec];
    let rows = all.filter(f => f.featured != null && f.reported);
    const extra = [];
    // keep the cards short: one line for doors and windows when they're all closed, and resting values out of the way
    const closed = (paths, word) => {
      const fs = rows.filter(f => paths.some(p => f.path === p));
      if (fs.length > 1 && fs.every(f => /closed/i.test(f.text || ''))) {
        rows = rows.filter(f => !fs.includes(f));
        extra.push([word, 'All closed']);
      }
    };
    if (sec === 'Doors and body') {
      closed(['state.body.front_left_door', 'state.body.front_right_door', 'state.body.rear_left_door', 'state.body.rear_right_door',
        'state.body.front_cargo', 'state.body.rear_cargo'], 'Doors');
      closed(['state.body.window_position.left_front', 'state.body.window_position.right_front',
        'state.body.window_position.left_rear', 'state.body.window_position.right_rear'], 'Windows');
    }
    const ALWAYS = /^state\.(hvac\.power|body\.door_locks|alarm\.status|sentry_state\.enablement_state|charging\.charge_state|power|gear_position|drive_mode)$/;
    const resting = f => f.kind === 'enum' && !ALWAYS.test(f.path) && /^(off|idle|none|no request|no message|blank no message|default|inactive|normal|disabled|not active.*|any)$/i.test(f.text || '');
    const quiet = rows.filter(resting);
    rows = rows.filter(f => !resting(f));
    if (sec === 'Climate') {
      const seats = all.filter(f => f.path.startsWith('state.hvac.seats.') && f.reported && !/^(off|unknown)/i.test(f.text || ''));
      if (seats.length) extra.push(['Seats on', seats.map(f => `${esc(f.label.replace(/ (heat|vent)/, m => ' ' + m.trim()))}: ${esc(f.text)}`).join('<br>')]);
    }
    if (sec === 'Security') {
      const why = all.filter(f => /inactive_reason_/.test(f.path) && f.reported && f.value === true)
        .map(f => f.path.split('inactive_reason_')[1].replace(/_/g, ' ').replace('uod', 'someone left inside').replace('veh occupied', 'someone in the car').replace('creature cmft mode', 'Keep Climate').replace('ota', 'software update').replace('soc', 'battery'));
      if (why.length) extra.push(['Sentry paused because', esc(why.join(', '))]);
    }
    if (sec === 'Car warnings' && !rows.length) extra.push(['Warnings', '<span class="good">None</span>']);
    if (!rows.length && !extra.length && !quiet.length) return '';
    const unknown = all.filter(f => f.unknown && !f.decoded && f.reported).length;
    return `<section class="card"><div class="cardhead"><h2>${esc(sec)}</h2><button class="link small" data-act="car-section" data-section="${esc(sec)}">All ${all.length} fields</button></div>
      <div class="kv" style="border:0;padding:0">${rows.map(f => `<div><span>${esc(f.label)}</span><span class="${fieldTone(f)}">${fieldValue(f)}</span></div>`).join('')}
      ${extra.map(([k, v]) => `<div><span>${k}</span><span>${v}</span></div>`).join('')}</div>
      ${quiet.length ? `<p class="small faint">Off or idle: ${quiet.map(f => esc(f.label)).join(', ')}.</p>` : ''}
      ${unknown ? `<p class="small faint">${unknown} more field${unknown > 1 ? 's' : ''} that python-lucidmotors doesn't name yet, under All fields.</p>` : ''}</section>`;
  }).join('');
  return `<div class="cargrid">${cards}</div>`;
}

function carAllShell(d) {
  const secs = d.sections.filter(sec => d.fields.some(f => f.section === sec));
  S.carFilter = S.carFilter || { q: '', section: '', unreported: false };
  const fl = S.carFilter;
  return `<section class="card">
    <div class="fields" style="align-items:flex-end">
      <div class="field" style="flex:1 1 260px"><label for="car-q">Search</label><input type="text" id="car-q" placeholder="Name, value or path, e.g. tire, open, #31" value="${esc(fl.q)}" autocomplete="off" spellcheck="false"></div>
      <div class="field" style="flex:0 1 220px"><label for="car-sec">Section</label><select id="car-sec"><option value="">All sections</option>${secs.map(sec => `<option ${fl.section === sec ? 'selected' : ''}>${esc(sec)}</option>`).join('')}</select></div>
      <div class="inline" style="padding-bottom:6px"><button class="switch" role="switch" id="car-unrep" aria-checked="${fl.unreported}" aria-labelledby="lbl-unrep" data-act="car-unreported"></button><span id="lbl-unrep" class="small muted">Show fields the car didn't report</span></div>
    </div>
    <p class="small faint" id="car-count"></p>
    <div id="car-list"></div>
    <p class="small faint">Fields marked <span class="badge">unknown</span> aren't named by python-lucidmotors yet (their numbers are where they sit in Lucid's data); <span class="badge">decoded</span> ones Gravitas has worked out. Other replies, like software history and charging records, are under Raw data.</p>
  </section>`;
}
function carAllList() {
  const d = S.car, fl = S.carFilter, q = fl.q.trim().toLowerCase();
  const shown = d.fields.filter(f => (fl.unreported || f.reported) && (!fl.section || f.section === fl.section)
    && (!q || `${f.label} ${f.path} ${fieldValue(f, true)} ${f.section}`.toLowerCase().includes(q)));
  $('#car-count').textContent = `Showing ${shown.length} of ${d.fields.length} fields${fl.unreported ? '' : ` (${d.fields.filter(f => !f.reported).length} not reported are hidden)`}`;
  const by = {};
  shown.forEach(f => (by[f.section] = by[f.section] || []).push(f));
  $('#car-list').innerHTML = shown.length ? d.sections.filter(sec => by[sec]).map(sec => `
    <h3 class="fsec">${esc(sec)} <span class="faint small">${by[sec].length}</span></h3>
    <table class="t ftable"><thead class="sr"><tr><th>Field</th><th>Value</th><th>Path</th></tr></thead><tbody>
    ${by[sec].map(f => `<tr><td>${esc(f.label)}${f.decoded ? ' <span class="badge" title="Not named by python-lucidmotors; Gravitas decodes it">decoded</span>' : f.unknown ? ' <span class="badge">unknown</span>' : ''}<code class="under">${esc(f.path)}</code></td>
      <td class="${fieldTone(f)}">${fieldValue(f)}</td><td class="fpath"><code>${esc(f.path)}</code></td></tr>`).join('')}
    </tbody></table>`).join('') : '<p class="empty">No fields match.</p>';
}

function maskRaw(v, key) {
  if (key && PERSONAL_KEYS.has(key)) return MASK;
  if (Array.isArray(v)) return v.map(x => maskRaw(x));
  if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, maskRaw(x, k)]));
  return v;
}
function jsonHtml(text) {
  return esc(text).replace(/(&quot;(?:[^&]|&(?!quot;))*?&quot;)(\s*:)?|\b(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?)\b|\b(true|false|null)\b/g,
    (m, str, colon, numv, lit) => str ? `<span class="${colon ? 'jk' : 'js'}">${str}</span>${colon || ''}` : numv ? `<span class="jn">${numv}</span>` : `<span class="jb">${lit}</span>`);
}
async function carRaw(call) {
  const d = await api(`/api/raw${call ? `?call=${encodeURIComponent(call)}` : ''}`);
  if (!S.car) { try { S.car = await api('/api/car'); } catch (e) { S.car = { fields: [] }; } }
  const data = d.data == null ? null : (hidePersonal() ? maskRaw(d.data) : d.data);
  const text = data == null ? '' : JSON.stringify(data, null, 2);
  S.rawText = text; S.rawCall = d.call;
  main.innerHTML = carHead({ ...S.car, ts: d.ts || S.car.ts }, 'raw') + `
    <section class="card">
      <div class="fields" style="align-items:flex-end">
        <div class="field" style="flex:0 1 280px"><label for="raw-call">Reply</label><select id="raw-call">${d.calls.map(c => `<option value="${c.call}" ${c.call === d.call ? 'selected' : ''} ${c.ts ? '' : 'disabled'}>${esc(c.label)}${c.ts ? '' : ' (none yet)'}</option>`).join('')}</select></div>
        <div class="inline" style="padding-bottom:2px"><button data-act="raw-copy" ${text ? '' : 'disabled'}>Copy</button><button data-act="raw-download" ${text ? '' : 'disabled'}>${IC.down}Download .json</button></div>
      </div>
      <p class="small muted">${data == null ? 'Nothing received yet for this reply.' : `<code>${esc(d.call)}</code>, received ${esc(ago(d.ts))} · ${num(text.length / 1024, 1)} KB${hidePersonal() ? ' · personal details hidden' : ''}`}</p>
      ${text ? `<pre class="json" tabindex="0" aria-label="Raw reply">${jsonHtml(text)}</pre>` : ''}
      <p class="small faint">Exactly what Lucid sent, as JSON. Fields python-lucidmotors doesn't name show as <code>#number</code>. Sentry photo links are always hidden because they open without a password. Your Lucid sign-in reply isn't kept at all, because it holds your login tokens.</p>
    </section>`;
}

/* ================================================================== ALERTS */
const ALERT_NUMS = { low_below: [1, 90, 'Battery percent'], plugin_below: [1, 100, 'Plug-in reminder percent'],
  unlocked_minutes: [1, 240, 'Minutes unlocked'], open_minutes: [1, 240, 'Minutes open'] };
function alertLabel(a, cfg) {
  // the numbers in each alert are boxes you can type in
  const text = a.template.replace('{tire_below_psi} psi', '{tire_below_psi}');
  return esc(text).replace(/\{(\w+)\}/g, (m, k) => {
    if (k === 'plugin_hour_text') {
      const opts = Array.from({ length: 12 }, (_, i) => i + 12).map(h => `<option value="${h}" ${h === cfg.plugin_hour ? 'selected' : ''}>${h === 12 ? 12 : h - 12} PM</option>`).join('');
      return `<select class="inline-in" data-setting="plugin_hour" aria-label="Plug-in reminder time">${opts}</select>`;
    }
    if (k === 'tire_below_psi') {
      const v = us() ? cfg.tire_below_psi : Math.round(cfg.tire_below_psi / 14.5038 * 100) / 100;
      return `<input type="number" class="inline-in" data-setting="tire_below_psi" ${us() ? 'min="15" max="60" step="1"' : 'min="1" max="4.2" step="0.05" data-scale="14.5038"'} value="${v}" aria-label="Tire pressure"> ${us() ? 'psi' : 'bar'}`;
    }
    const [min, max, label] = ALERT_NUMS[k] || [0, 9999, k];
    return `<input type="number" class="inline-in" data-setting="${k}" min="${min}" max="${max}" step="1" value="${esc(cfg[k])}" aria-label="${label}">`;
  });
}
async function alerts() {
  const d = await api('/api/alerts'), cfg = d.settings;
  S.units = cfg.units;
  main.innerHTML = `
    <header class="head"><div><p class="eyebrow">Alerts</p><h1>Alerts on your phone</h1><p class="muted" style="margin-top:6px">Sent through ntfy, a free notification app. No account needed.</p></div></header>
    <section class="row">
      <div class="card grow1"><h2>Set up your phone (once)</h2>
        <ol style="margin:0;padding-left:20px;display:flex;flex-direction:column;gap:10px">
          <li>Install <b>ntfy</b> from the App Store or Google Play.</li>
          <li>Tap <b>+</b> (Subscribe to topic) and type this topic name exactly:<div class="inline" style="margin-top:6px"><code style="font-size:15px;background:var(--bg);border:1px solid var(--line2);border-radius:8px;padding:6px 10px">${esc(cfg.ntfy_topic)}</code><button class="ghost" data-act="copy" data-text="${esc(cfg.ntfy_topic)}">Copy</button></div>
            <p class="small faint" style="margin-top:6px">Server: ${esc(cfg.ntfy_server)}. The topic name works like a password, so keep it to yourself.</p></li>
          <li>Send a test: <button class="primary" data-act="test-alert">${IC.bell}Send test alert</button> <span id="test-result" class="small"></span></li>
        </ol>
        <details><summary class="small faint" style="cursor:pointer">Use your own ntfy server</summary>
          <div class="fields" style="margin-top:12px">
            ${field(cfg, 'ntfy_server', 'Server', cfg.ntfy_server, { type: 'url', style: 'flex:1 1 220px' })}
            ${field(cfg, 'ntfy_topic', 'Topic', cfg.ntfy_topic, { type: 'text', style: 'flex:1 1 180px' })}
            <div class="field" style="flex:1 1 180px"><label for="f-ntfy_token">Access token</label><input type="password" id="f-ntfy_token" data-setting="ntfy_token" autocomplete="off" placeholder="${cfg.ntfy_token_set ? 'Saved. Type a new one to replace it' : 'Only if your server needs one'}">
              <span class="help" id="o-ntfy_token">${cfg.ntfy_token_set ? `${cfg.ntfy_token_from_env ? 'From NTFY_TOKEN in your .env file. ' : ''}<button class="link" data-act="clear-token">Remove token</button>` : ''}</span></div>
          </div></details>
      </div>
      <div class="card grow1"><h2>Send me an alert when</h2>
        <p class="small faint">Type in the boxes to change the numbers.</p>
        <ul class="rules">${cfg.alert_list.map(a => `<li><span id="lbl-${a.key}" class="alert-text">${alertLabel(a, cfg)}</span><button class="switch" role="switch" aria-checked="${a.on}" aria-label="${esc(a.label)}" data-act="toggle-alert" data-key="${a.key}"></button></li>`).join('')}</ul>
      </div>
    </section>
    <section class="card"><h2>Recent alerts</h2>${alertList(d.recent, true)}</section>`;
}

/* ================================================================== SETTINGS */
function origin(cfg, key) {
  const env = cfg.from_env && cfg.from_env[key], edited = (cfg.edited || []).includes(key);
  if (edited) return `Changed here · <button class="link" data-act="reset" data-key="${key}">Reset to ${env ? `the .env value` : 'default'}</button>`;
  if (env) return `From ${esc(env)} in your .env file`;
  return '';
}
function field(cfg, key, label, value, opts = {}) {
  const attrs = [opts.step ? `step="${opts.step}"` : '', opts.min != null ? `min="${opts.min}"` : '', opts.max != null ? `max="${opts.max}"` : '',
    opts.placeholder ? `placeholder="${esc(opts.placeholder)}"` : '', opts.list ? `list="${opts.list}"` : '', opts.type && opts.type !== 'number' ? 'autocomplete="off" spellcheck="false"' : ''].join(' ');
  return `<div class="field" style="${opts.style || ''}"><label for="f-${key}">${label}</label><div class="inline">${opts.pre ? `<span class="faint">${esc(opts.pre)}</span>` : ''}<input type="${opts.type || 'number'}" id="f-${key}" data-setting="${key}" value="${esc(value)}" ${attrs}>${opts.unit ? `<span class="faint">${esc(opts.unit)}</span>` : ''}</div>${opts.help ? `<span class="help">${opts.help}</span>` : ''}<span class="help" id="o-${key}">${origin(cfg, key)}</span></div>`;
}
function switchRow(cfg, key, label, help) {
  return `<div class="rules" style="list-style:none"><li style="display:flex;justify-content:space-between;align-items:center;gap:16px;padding:10px 0"><span id="lbl-${key}">${label}${help ? `<span class="small faint" style="display:block">${help}</span>` : ''}<span class="help" style="display:block" id="o-${key}">${origin(cfg, key)}</span></span><button class="switch" role="switch" aria-checked="${cfg[key]}" aria-labelledby="lbl-${key}" data-act="toggle-setting" data-key="${key}"></button></li></div>`;
}
function accountCard(d) {
  const a = d.account, st = d.status, cfg = d.settings, signedIn = !!a.lucid_username && a.lucid_password_saved;
  const regions = Object.entries(cfg.regions).map(([k, v]) => `<option value="${k}" ${cfg.lucid_region === k ? 'selected' : ''}>${esc(v)}</option>`).join('');
  return `<section class="card" id="account"><div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap"><h2 style="margin:0">Lucid account</h2>${statusPill(st)}</div>
    <p class="small muted">${signedIn ? `Signed in as <b>${esc(a.lucid_username)}</b>${a.lucid_from_env ? ' (from your .env file)' : ''}. Last good reading: ${esc(ago(st.last_ok))}.` : 'Sign in with the email and password you use for the Lucid app.'}${st.state !== 'ok' && st.state !== 'no_password' && st.message ? ` <span class="${st.state === 'starting' ? 'faint' : 'warn'}">${esc(st.message)}</span>` : ''}</p>
    <form data-form="sign-in" class="fields" autocomplete="on">
      <div class="field" style="flex:1 1 240px"><label for="acc-user">Email</label><input type="email" id="acc-user" name="username" autocomplete="username" required value="${esc(a.lucid_username)}"></div>
      <div class="field" style="flex:1 1 200px"><label for="acc-pass">Password</label><input type="password" id="acc-pass" name="password" autocomplete="current-password" placeholder="${a.lucid_password_saved ? 'Saved. Leave empty to keep it' : ''}" ${a.lucid_password_saved ? '' : 'required'}></div>
      <div class="field" style="flex:0 1 220px"><label for="acc-region">Region</label><select id="acc-region" name="region">${regions}</select></div>
      <div class="field" style="justify-content:flex-end;align-self:flex-end"><button class="primary" type="submit" id="signin-btn">${signedIn ? 'Sign in again' : 'Sign in'}</button></div>
    </form>
    <p id="signin-result" class="small" aria-live="polite"></p>
    <p class="small faint">Your password stays on this computer, in Gravitas's data folder, and is never shown again. Gravitas only reads from Lucid. It can't unlock, open or start the car.</p>
    <details><summary class="small faint" style="cursor:pointer">More</summary>
      <div class="fields" style="margin-top:12px">${field(cfg, 'lucid_vin', 'Which car (VIN)', cfg.lucid_vin, { type: 'text', style: 'flex:0 1 260px', placeholder: 'Only if your account has more than one car' })}</div>
      <div class="inline" style="margin-top:12px"><button data-act="refresh">${IC.refresh}Check the car now</button>${signedIn ? '<button class="ghost" data-act="sign-out">Sign out of Lucid</button>' : ''}
        <a class="btn" href="/api/export/trips.csv" download>${IC.down}Trips CSV</a><a class="btn" href="/api/export/charges.csv" download>${IC.down}Charging CSV</a></div>
      <p class="small faint" style="margin-top:8px">Gravitas ${esc(st.version)}. Car is ${esc(st.mode)}.</p>
    </details>
  </section>`;
}
function pagePasswordCard(a) {
  const on = a.web_password_on;
  return `<section class="card" id="page-password"><h2>Password for this page</h2>
    <p class="small ${on ? 'muted' : 'warn'}">${on ? `On. User name: <b>${esc(a.web_username)}</b>${a.web_password_from_env ? ' (from WEB_PASSWORD in your .env file)' : ''}.` : 'Off. Anyone on your home network who opens this page can see where the car is and change these settings, including the Lucid sign-in.'}</p>
    <form data-form="page-password" class="fields" autocomplete="on">
      <input type="text" name="user-hint" autocomplete="username" value="${esc(a.web_username)}" hidden>
      <div class="field" style="flex:0 1 180px"><label for="pp-user">User name</label><input type="text" id="pp-user" name="username" autocomplete="off" value="${esc(a.web_username)}"></div>
      ${on ? `<div class="field" style="flex:1 1 180px"><label for="pp-current">Current password</label><input type="password" id="pp-current" name="current" autocomplete="current-password" required></div>` : ''}
      <div class="field" style="flex:1 1 180px"><label for="pp-new">${on ? 'New password' : 'Password'}</label><input type="password" id="pp-new" name="password" autocomplete="new-password" minlength="8" required></div>
      <div class="field" style="flex:1 1 180px"><label for="pp-confirm">Type it again</label><input type="password" id="pp-confirm" name="confirm" autocomplete="new-password" minlength="8" required></div>
      <div class="field" style="justify-content:flex-end;align-self:flex-end"><button class="primary" type="submit">${on ? 'Change password' : 'Turn on password'}</button></div>
    </form>
    <p id="pp-result" class="small" aria-live="polite"></p>
    ${on ? '<div><button class="ghost" data-act="password-off">Turn the password off</button></div>' : ''}
    <p class="small faint">Your browser asks for it once and remembers it. Forgot it? Add <code>RESET_WEB_PASSWORD=yes</code> to your .env file, restart Gravitas, then take that line out again.</p>
  </section>`;
}

async function settings() {
  const d = await api('/api/settings'), cfg = d.settings, st = d.status;
  S.units = cfg.units;
  const home = cfg.home, money_ = cfg.currency;
  const browserTz = (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (e) { return ''; } })();
  const price = (key, label, help) => field(cfg, key, label, cfg[key], { step: 0.001, min: 0, pre: money_, unit: 'per kWh', help });
  main.innerHTML = `
    <header class="head"><div><p class="eyebrow">Settings</p><h1>Settings</h1><p class="muted" style="margin-top:6px">Changes save as you make them. Values from your .env file are only starting points: anything you change here wins.</p></div></header>
    ${accountCard(d)}
    <section class="card"><h2>Electricity prices</h2>
      <p class="small muted">Use the all-in price per kWh from your bill (supply plus delivery). Leave out fixed monthly charges.</p>
      <div class="fields">
        ${price('home_rate', 'Home price')}
        ${price('public_rate', 'Public charging estimate', 'Set 0 if your charging plan is free. You can type the real cost of any session.')}
      </div>
      ${switchRow(cfg, 'tou', 'Cheaper price at night (time-of-use plan)')}
      <div class="fields ${cfg.tou ? '' : 'hidden'}">
        ${price('offpeak_rate', 'Night price', 'The price above becomes the daytime price.')}
        ${field(cfg, 'offpeak_start', 'From', cfg.offpeak_start, { unit: ':00', min: 0, max: 23 })}${field(cfg, 'offpeak_end', 'Until', cfg.offpeak_end, { unit: ':00', min: 0, max: 23 })}
      </div>
      <div><button data-act="recalc">Apply these prices to past trips and sessions</button></div>
    </section>
    <section class="card"><h2>Home and places</h2>
      <p>${home ? 'Home is set.' : 'Home is not set yet.'} <span class="help" id="o-home">${origin(cfg, 'home')}</span></p>
      <div class="inline"><button data-act="home-here">${IC.pin}Use the car's current location as Home</button>${home ? '<button class="ghost" data-act="home-clear">Clear Home</button>' : ''}</div>
      <p class="small faint">Press it while the car is parked at home. To name other places, open a trip and use "Name these places".</p>
      <div class="fields">${field(cfg, 'home_radius_m', 'Counts as Home within', cfg.home_radius_m, { unit: 'meters', min: 30, max: 2000 })}</div>
      ${d.places.length ? `<ul class="rules">${d.places.map(p => `<li><span>${esc(p.name)}</span><button class="ghost" data-act="delete-place" data-id="${p.id}">Remove</button></li>`).join('')}</ul>` : ''}
      ${switchRow(cfg, 'place_names', 'Look up place names on OpenStreetMap', 'Sends the start and end points of trips (not your saved places) to OpenStreetMap to get names like a store or street.')}
    </section>
    <section class="card"><h2>Display</h2>
      <div class="seg" role="group" aria-label="Units"><button aria-pressed="${cfg.units === 'us'}" data-act="units" data-units="us">Miles, °F, psi</button><button aria-pressed="${cfg.units === 'metric'}" data-act="units" data-units="metric">Kilometers, °C, bar</button></div>
      <span class="help" id="o-units">${origin(cfg, 'units')}</span>
      <div class="fields">
        ${field(cfg, 'currency', 'Currency symbol', cfg.currency, { type: 'text', style: 'flex:0 1 140px' })}
        ${field(cfg, 'timezone', 'Time zone', cfg.timezone, { type: 'text', style: 'flex:1 1 240px', list: 'tz-list', help: 'Used for days, weeks and months, and for the night price.' })}
        ${field(cfg, 'app_url', 'Address of this page', cfg.app_url, { type: 'url', style: 'flex:1 1 320px', help: 'Tapping an alert on your phone opens this address.' })}
      </div>
      <datalist id="tz-list">${d.timezones.map(z => `<option value="${esc(z)}">`).join('')}</datalist>
      <div class="inline">${browserTz && browserTz !== cfg.timezone ? `<button class="ghost" data-act="use-browser-tz" data-tz="${esc(browserTz)}">Use this device's time zone (${esc(browserTz)})</button>` : ''}${cfg.app_url !== location.origin ? `<button class="ghost" data-act="use-this-address">Use ${esc(location.origin)} as the address</button>` : ''}</div>
      <details><summary class="small faint" style="cursor:pointer">Map style</summary>
        <div class="fields" style="margin-top:12px">
          ${field(cfg, 'carto_key', 'CARTO key (optional)', cfg.carto_key, { type: 'text', style: 'flex:1 1 100%', help: 'For CARTO\'s dark map instead of OpenStreetMap\'s. Free, no account: <a href="https://carto.com/basemaps/apikey/" target="_blank" rel="noopener">carto.com/basemaps/apikey</a>. Used only while the tiles address below is the default.' })}
          ${field(cfg, 'map_tiles', 'Map tiles address', cfg.map_tiles, { type: 'url', style: 'flex:1 1 100%', help: 'Any map tile address with {z}, {x} and {y} in it. OpenStreetMap\'s tiles are shown darkened to match the page.' })}
          ${field(cfg, 'map_attribution', 'Map credit', cfg.map_attribution, { type: 'text', style: 'flex:1 1 100%', help: 'Shown in the corner of maps. Links are allowed.' })}
        </div></details>
    </section>
    ${pagePasswordCard(d.account)}
    <section class="card"><h2>How often to check the car</h2>
      <p class="small muted">Checking reads Lucid's servers. It doesn't wake the car or use its battery.</p>
      <div class="fields">${field(cfg, 'poll_drive', 'While driving', cfg.poll_drive, { unit: 's', min: 15, max: 300 })}${field(cfg, 'poll_charge', 'While charging', cfg.poll_charge, { unit: 's', min: 30, max: 600 })}${field(cfg, 'poll_awake', 'Parked, awake', cfg.poll_awake, { unit: 's', min: 30, max: 600 })}${field(cfg, 'poll_asleep', 'Parked, asleep', cfg.poll_asleep, { unit: 's', min: 60, max: 1800 })}</div>
    </section>
    <section class="card"><h2>Trips, Sentry and history</h2>
      <div class="fields">
        ${field(cfg, 'trip_stop_seconds', 'A stop longer than this starts a new trip', cfg.trip_stop_seconds, { unit: 's', min: 60, max: 1800 })}
        ${field(cfg, 'sentry_minutes', 'Check for new Sentry events every', cfg.sentry_minutes, { unit: 'min (0 = never)', min: 0, max: 1440 })}
        ${field(cfg, 'keep_detail_days', 'Keep detailed readings for', cfg.keep_detail_days, { unit: 'days', min: 30, max: 36500, help: 'Trips, charging sessions and daily records are always kept.' })}
      </div>
    </section>`;
}

/* ================================================================== actions */
async function loadConfig() {
  try { S.cfg = await api('/api/config'); S.units = S.cfg.units; } catch (e) { /* keep the defaults */ }
}
function showOrigins(cfg) {
  document.querySelectorAll('[id^="o-"]').forEach(el => {
    const key = el.id.slice(2);
    if (key !== 'ntfy_token' && cfg.from_env) el.innerHTML = origin(cfg, key);
  });
}
async function saveSetting(key, value) {
  try { const r = await post('/api/settings', { [key]: value }); await loadConfig(); showOrigins(r.settings); toast('Saved'); }
  catch (e) { toast(e.message); if (S.page === 'settings' || S.page === 'alerts') render(); }
}
const ACTIONS = {
  async refresh() { await post('/api/refresh'); toast('Checking the car…'); setTimeout(() => render(true), 4000); },
  async 'retry-login'() { await post('/api/login/retry'); toast('Signing in…'); setTimeout(() => render(true), 5000); },
  async 'home-here'() {
    if (!confirm("Use the car's current location as Home? Do this only while it's parked at home.")) return;
    try { await post('/api/home', {}); toast('Home saved'); render(); } catch (e) { toast(e.message); }
  },
  async 'home-clear'() { await post('/api/home', { clear: true }); render(); },
  range(el) { S.tripRange = el.dataset.range; if (location.hash.startsWith('#/trips/')) location.hash = '#/trips'; else render(); },
  'more-trips'() { S.moreTrips && S.moreTrips(); },
  async 'name-place'(el) {
    const name = prompt('Name this place (for example Home, Work, School):', el.dataset.current || '');
    if (!name || !name.trim()) return;
    await post('/api/places', { name: name.trim(), lat: +el.dataset.lat, lon: +el.dataset.lon });
    toast('Saved. Past trips there are renamed too.'); render();
  },
  async 'delete-place'(el) { await api(`/api/places/${el.dataset.id}`, { method: 'DELETE' }); render(); },
  async 'edit-cost'(el) {
    const v = prompt('What did this session cost? Leave empty to go back to the estimate.', el.dataset.cost);
    if (v === null) return;
    const n = v.trim() === '' ? null : parseFloat(v.replace(/[^0-9.,-]/g, '').replace(',', '.'));
    if (n !== null && isNaN(n)) { toast('That isn\'t a number'); return; }
    await post(`/api/charges/${el.dataset.id}`, { cost: n }); render();
  },
  async 'toggle-alert'(el) {
    const on = el.getAttribute('aria-checked') !== 'true';
    el.setAttribute('aria-checked', on);
    await saveSetting('alerts', { [el.dataset.key]: on });
  },
  async 'toggle-setting'(el) {
    const on = el.getAttribute('aria-checked') !== 'true';
    el.setAttribute('aria-checked', on);
    await saveSetting(el.dataset.key, on);
    if (el.dataset.key === 'tou') render();
  },
  async units(el) { await saveSetting('units', el.dataset.units); render(); },
  async 'use-this-address'() { await saveSetting('app_url', location.origin); render(); },
  async 'use-browser-tz'(el) { await saveSetting('timezone', el.dataset.tz); render(); },
  async reset(el) { await post('/api/settings', { reset: [el.dataset.key] }); await loadConfig(); toast('Back to the starting value'); render(); },
  async 'clear-token'() { await saveSetting('ntfy_token', ''); render(); },
  async 'sign-out'() {
    if (!confirm('Sign out of Lucid? Gravitas stops reading the car until you sign in again. Your history is kept.')) return;
    await post('/api/account/signout'); toast('Signed out'); render();
  },
  async 'password-off'() {
    const current = $('#pp-current'), out = $('#pp-result');
    if (!current.value) { out.textContent = 'Type the current password first.'; out.className = 'small bad'; current.focus(); return; }
    if (!confirm('Turn off the password for this page? Anyone on your network could then open it.')) return;
    try { await post('/api/page-password', { off: true, current: current.value }); toast('Password turned off'); setTimeout(() => location.reload(), 800); }
    catch (e) { out.textContent = e.message; out.className = 'small bad'; }
  },
  async 'test-alert'() {
    const out = $('#test-result'); out.textContent = 'Sending…'; out.className = 'small faint';
    try {
      const r = await post('/api/alerts/test');
      out.textContent = r.sent ? 'Sent. Check your phone.' : `Not sent: ${r.error}`; out.className = r.sent ? 'small good' : 'small bad';
    } catch (e) { out.textContent = e.message; out.className = 'small bad'; }
  },
  async recalc() { if (!confirm('Recalculate the cost of past trips and charging with these prices? Costs you typed in stay as they are.')) return; await post('/api/recalculate'); toast('Done'); },
  async copy(el) { try { await navigator.clipboard.writeText(el.dataset.text); toast('Copied'); } catch (e) { toast('Copy it by hand: ' + el.dataset.text); } },
  async 'delete-trip'(el) {
    if (!confirm("Delete this trip? It disappears from your trips and totals. The car's readings stay. This can't be undone.")) return;
    try { await del(`/api/trips/${el.dataset.id}`); toast('Trip deleted'); location.hash = '#/trips'; render(); }
    catch (e) { toast(e.message); }
  },
  'hide-personal'(el) { setHidePersonal(el.getAttribute('aria-checked') !== 'true'); render(); },
  'car-section'(el) { S.carFilter = { q: '', section: el.dataset.section, unreported: false }; location.hash = '#/car/all'; },
  'car-unreported'(el) { const on = el.getAttribute('aria-checked') !== 'true'; el.setAttribute('aria-checked', on); S.carFilter.unreported = on; carAllList(); },
  async 'raw-copy'() { try { await navigator.clipboard.writeText(S.rawText); toast('Copied'); } catch (e) { toast("Couldn't copy: select the text and copy it instead"); } },
  'raw-download'() {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([S.rawText], { type: 'application/json' }));
    a.download = `gravitas-${S.rawCall}-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-')}.json`;
    document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  },
};
main.addEventListener('click', e => {
  const a = e.target.closest('[data-act]');
  if (a && ACTIONS[a.dataset.act] && a.tagName !== 'SELECT') { e.preventDefault(); ACTIONS[a.dataset.act](a); return; }
  const row = e.target.closest('tr[data-href]');
  if (row && !e.target.closest('a,button')) location.hash = row.dataset.href;
});
const FORMS = {
  async 'sign-in'(f) {
    const out = $('#signin-result'), btn = $('#signin-btn');
    btn.disabled = true; out.textContent = 'Signing in to Lucid…'; out.className = 'small faint';
    try {
      const r = await post('/api/account', { username: f.username.value.trim(), password: f.password.value, region: f.region.value });
      f.password.value = '';
      out.textContent = r.warning || 'Signed in. Reading the car…'; out.className = r.warning ? 'small warn' : 'small good';
      await loadConfig(); setTimeout(() => { if (S.page === 'settings') render(); }, 5000);
    } catch (e) { out.textContent = e.message; out.className = 'small bad'; }
    btn.disabled = false;
  },
  async 'page-password'(f) {
    const out = $('#pp-result');
    if (f.password.value !== f.confirm.value) { out.textContent = "The two passwords don't match."; out.className = 'small bad'; return; }
    try {
      await post('/api/page-password', { username: f.username.value.trim(), password: f.password.value, current: f.current ? f.current.value : '' });
      out.textContent = 'Saved. Your browser will ask for the new password now.'; out.className = 'small good';
      setTimeout(() => location.reload(), 1500);
    } catch (e) { out.textContent = e.message; out.className = 'small bad'; }
  },
};
main.addEventListener('submit', e => {
  const f = e.target;
  if (f.dataset.form && FORMS[f.dataset.form]) { e.preventDefault(); FORMS[f.dataset.form](f); }
});
main.addEventListener('input', e => {
  if (e.target.id === 'car-q') { S.carFilter.q = e.target.value; carAllList(); }
});
main.addEventListener('change', e => {
  const el = e.target;
  if (el.id === 'car-sec') { S.carFilter.section = el.value; carAllList(); return; }
  if (el.id === 'raw-call') { location.hash = `#/car/raw/${el.value}`; return; }
  if (el.id === 'month') { S.chargeMonth = el.value; if (location.hash.startsWith('#/charging/')) location.hash = '#/charging'; else render(); return; }
  if (el.dataset.setting) {
    if (el.dataset.setting === 'ntfy_token' && !el.value.trim()) return;
    let v = el.type === 'number' ? parseFloat(el.value) : el.value;
    if (el.type === 'number' && isNaN(v)) return;
    if (el.dataset.scale) v = v * parseFloat(el.dataset.scale);
    saveSetting(el.dataset.setting, v);
  }
});

/* ================================================================== router */
const PAGES = { '': overview, car, '3d': view3d, trips, charging, health, alerts, settings };
async function render(refresh) {
  const parts = location.hash.replace(/^#\/?/, '').split('/');
  const page = PAGES[parts[0]] ? parts[0] : '';
  document.querySelectorAll('.nav a.item').forEach(a => a.toggleAttribute('aria-current', (a.dataset.page === (page || 'overview'))));
  document.querySelectorAll('.nav a.item[aria-current]').forEach(a => a.setAttribute('aria-current', 'page'));
  const changed = S.page !== page;
  S.page = page; S.charts = {}; hideTip();
  dropCar3d();
  if (changed) { S.ovMap = null; window.scrollTo(0, 0); }
  main.classList.add('loading');
  if (!S.cfg.version) await loadConfig();
  try { await PAGES[page](page === '' ? refresh && !changed : parts.slice(1)); }
  catch (e) { main.innerHTML = `<div class="banner bad" role="alert"><span class="bad">${IC.alert}</span><div class="grow"><b>Couldn't load this page</b><p class="small muted">${esc(e.message)}</p></div><button data-act="refresh">Try again</button></div>`; }
  main.classList.remove('loading');
  document.title = `${{ '': 'Overview', car: 'Car', '3d': '3D view', trips: 'Trips', charging: 'Charging', health: 'Health', alerts: 'Alerts', settings: 'Settings' }[page]} · Gravitas`;
}
window.addEventListener('hashchange', () => render());
document.getElementById('host').textContent = location.host;
setInterval(() => { if (!document.hidden && S.page === '') render(true); }, 30000);
document.addEventListener('visibilitychange', () => { if (!document.hidden && S.page === '') render(true); });
render();
