/* Gravitas: the 3D car (Car page, "3D view" tab).

   An original, generic SUV (or sedan for an Air) built in code from smooth cross-sections, no model files.
   It is painted, trimmed and seated from the car's own settings, and its doors, windows, frunk, liftgate or
   trunk, charge port, lights, mirrors, tires, seats and ride height show what the car last reported.
   Drag to turn it, tap a part for details. Read-only: nothing here talks to the car. */
import {
  ACESFilmicToneMapping, AdditiveBlending, BackSide, BoxGeometry, BufferGeometry, CanvasTexture, CatmullRomCurve3,
  CircleGeometry, Color, CylinderGeometry, DirectionalLight, DoubleSide, ExtrudeGeometry, Float32BufferAttribute, Group,
  HemisphereLight, LatheGeometry, LineBasicMaterial, LineLoop, Mesh, MeshBasicMaterial, MeshPhysicalMaterial,
  MeshStandardMaterial, PCFSoftShadowMap, PerspectiveCamera, PlaneGeometry, PMREMGenerator, Raycaster, RepeatWrapping,
  Scene, Shape, ShapeUtils, SphereGeometry, Sprite, SpriteMaterial, SRGBColorSpace, TorusGeometry, TubeGeometry, Vector2,
  Vector3, WebGLRenderer, OrbitControls, RoundedBoxGeometry,
} from './vendor/three-0.188.0.min.js';

/* ------------------------------------------------------------------ what the car's settings look like */
// Approximate colours: Lucid doesn't publish exact values, and screens differ.
const PAINT = {
  eureka_gold: ['Eureka Gold', '#a88f62', 0.75], stellar_white: ['Stellar White', '#e9ebea', 0.15], infinite_black: ['Infinite Black', '#0f1012', 0.55],
  cosmos_silver: ['Cosmos Silver', '#b0b4b8', 0.85], quantum_grey: ['Quantum Grey', '#55595e', 0.7], zenith_red: ['Zenith Red', '#7a1420', 0.6],
  fathom_blue: ['Fathom Blue', '#1f3156', 0.65], sapphire_blue: ['Sapphire Blue', '#1c3a8c', 0.7], lunar_titanium: ['Lunar Titanium', '#8a867e', 0.85],
  aurora_green: ['Aurora Green', '#2f463b', 0.65], supernova_bronze: ['Supernova Bronze', '#775739', 0.75], gloss_black_primary: ['Gloss Black', '#0c0c0e', 0.2],
};
const TRIM = {   // name, colour, roughness, metalness
  platinum: ['Platinum (bright trim)', '#d3d6da', 0.16, 1], stealth: ['Stealth (black trim)', '#0d0e10', 0.22, 0.35],
  sapphire: ['Sapphire', '#13151a', 0.25, 0.5], surfrider: ['Surfrider', '#bfc3c7', 0.25, 0.9], base: ['Standard trim', '#1a1c20', 0.35, 0.3],
};
const INTERIOR = {
  santa_cruz: '#d2cdc2', tahoe: '#2c2e32', mojave: '#8a5c3d', mojave_purluxe: '#8f684a', santa_monica: '#cbc2b1',
  big_basin: '#6d5c4c', yosemite: '#c5c5c0', ojai: '#d5cbbb', sapphire: '#1f222e',
};
const RIMS = {   // spokes (0 = aero disc), spoke width at the rim, colour
  dream: [10, 0.05], dream_magnesium: [10, 0.05, '#3a3d42'], blade: [5, 0.11], blade_graphite: [5, 0.11, '#34373c'],
  lite: [5, 0.09], lite_stealth: [5, 0.09, '#232529'], range: [0], range_stealth: [0, 0, '#232529'], sport: [10, 0.045],
  sport_stealth: [10, 0.045, '#232529'], sport_luster: [10, 0.045, '#e2e5e8'], sapphire_package: [7, 0.07, '#2a2d33'],
  aether: [0], orion: [5, 0.1], voyager: [7, 0.07],
};

// Proportions in metres. x runs front (+) to back (-), y is up, z runs left (-) to right (+).
const SPEC = {
  gravity: {
    xN: 2.5, xT: -2.5, axF: 1.55, axR: -1.55, r: 0.385, a: 0.475, sill: 0.235, noseBot: 0.31, tailBot: 0.35,
    hoodTip: 0.68, hoodFront: 0.79, cowl: 0.99, belt0: 0.995, belt1: 1.05, tailTop: 1.03, hwMax: 0.99, hwNose: 0.9, hwTail: 0.94,
    noseR: 0.42, tailR: 0.22, A0: 1.05, A1: 0.08, D1: -2.04, D0: -2.43, yR: 1.64, B: -0.05, C: -1.15, rear: 'liftgate',
    rows: [0.3, -0.62, -1.5], cladding: true, track: 0.855,
  },
  air: {
    xN: 2.49, xT: -2.49, axF: 1.5, axR: -1.46, r: 0.36, a: 0.45, sill: 0.2, noseBot: 0.25, tailBot: 0.33,
    hoodTip: 0.58, hoodFront: 0.68, cowl: 0.86, belt0: 0.87, belt1: 0.935, tailTop: 0.92, hwMax: 0.97, hwNose: 0.87, hwTail: 0.91,
    noseR: 0.42, tailR: 0.3, A0: 1.0, A1: -0.06, D1: -0.92, D0: -1.78, yR: 1.4, B: -0.15, C: -1.27, rear: 'trunk',
    rows: [0.12, -0.86], cladding: false, track: 0.84,
  },
};
const RIDE = { lowest: -0.045, low: -0.025, standard: 0, high: 0.03, highest: 0.055 };
const DOOR_KEY = { fl: 'front left', fr: 'front right', rl: 'rear left', rr: 'rear right' };
const TIRE_WARN = { fl: 'left_front', fr: 'right_front', rl: 'left_rear', rr: 'right_rear' };
const ACCENT = '#5E9EFF', HEAT = '#ff7a1a', COOL = '#3fa2ff', AMBER = '#ffae1a';

// indices into a lower-body half section (27 points, bottom centre to top centre)
const LB = { corner: 4, side: 8, shoulder: 15, top: 22, end: 26 };
// indices into a glass-house half section (17 points, base to roof centre)
const GH = { trim: 1, pillar: 6, roof: 12, end: 16 };

/* ------------------------------------------------------------------ helpers */
const lerp = (a, b, t) => a + (b - a) * t;
const clamp01 = t => Math.max(0, Math.min(1, t));
const smooth = t => { t = clamp01(t); return t * t * (3 - 2 * t); };

// The car's shape as functions of x: bottom, top, half width, shoulder radius, floor (raised over the wheels).
function shapeOf(P) {
  const eN = x => clamp01((x - (P.xN - P.noseR)) / P.noseR);
  const eT = x => clamp01((P.xT + P.tailR - x) / P.tailR);
  const yb = x => {
    let y = P.sill;
    if (x > P.axF + P.a) y = lerp(P.sill, P.noseBot, smooth((x - P.axF - P.a) / (P.xN - P.axF - P.a)));
    if (x < P.axR - P.a) y = lerp(P.sill, P.tailBot, smooth((P.axR - P.a - x) / (P.axR - P.a - P.xT)));
    return y + 0.05 * eN(x) ** 2 + 0.05 * eT(x) ** 2;
  };
  const yt = x => {
    let y;
    if (x >= P.A0) y = lerp(P.cowl, P.hoodFront, (x - P.A0) / (P.xN - P.A0));
    else if (x >= P.D0) y = lerp(P.belt1, P.belt0, (x - P.D0) / (P.A0 - P.D0));
    else y = lerp(P.tailTop, P.belt1, (x - P.xT) / (P.D0 - P.xT));
    return y - (P.hoodFront - P.hoodTip) * eN(x) ** 2 - 0.07 * eT(x) ** 2;
  };
  const hw = x => {
    let w = P.hwMax;
    w += 0.014 * (Math.exp(-(((x - P.axF) / 0.38) ** 2)) + Math.exp(-(((x - P.axR) / 0.38) ** 2)));
    if (x > P.axF) w = lerp(w, P.hwNose, smooth((x - P.axF) / (P.xN - P.axF)));
    if (x < P.axR) w = lerp(w, P.hwTail, smooth((P.axR - x) / (P.axR - P.xT)));
    return w * (1 - 0.11 * eN(x) ** 2.2) * (1 - 0.07 * eT(x) ** 2);
  };
  const R = x => lerp(lerp(0.11, 0.19, eN(x)), 0.15, eT(x));
  const floor = x => {
    let f = yb(x);
    for (const ax of [P.axF, P.axR]) { const d = x - ax; if (Math.abs(d) < P.a) f = Math.max(f, P.r + Math.sqrt(P.a * P.a - d * d)); }
    return f;
  };
  const roofY = x => {
    if (x >= P.A1) { const t = clamp01((P.A0 - x) / (P.A0 - P.A1)); return lerp(yt(P.A0), P.yR, 1 - (1 - t) ** 1.3); }
    if (x >= P.D1) { const t = (x - P.D1) / (P.A1 - P.D1); return lerp(P.yR - 0.02, P.yR, t) + 0.012 * Math.sin(t * Math.PI); }
    const t = clamp01((x - P.D0) / (P.D1 - P.D0)); return lerp(yt(P.D0), P.yR - 0.02, 1 - (1 - t) ** 1.45);
  };
  // lower body half section at x
  const lower = x => {
    const b = yb(x), t = yt(x), w = hw(x), fl = floor(x), h = t - b;
    const r = Math.min(R(x), h * 0.4), rb = Math.min(0.08, h * 0.22), wb = w - 0.055, ws = w - 0.02;
    const pts = [];
    for (let i = 0; i < 4; i++) pts.push([(wb - rb) * i / 4, b]);
    for (let i = 0; i <= 4; i++) { const a = -Math.PI / 2 + (Math.PI / 2) * i / 4; pts.push([wb - rb + rb * Math.cos(a), b + rb + rb * Math.sin(a)]); }
    const y0 = b + rb, y1 = t - r, bulge = w - (wb + ws) / 2;
    for (let i = 1; i < 8; i++) { const k = i / 8; pts.push([lerp(wb, ws, k) + bulge * 4 * k * (1 - k), lerp(y0, y1, k)]); }
    for (let i = 0; i <= 6; i++) { const a = (Math.PI / 2) * i / 6; pts.push([ws - r + r * Math.cos(a), y1 + r * Math.sin(a)]); }
    for (let i = 1; i <= 4; i++) pts.push([(ws - r) * (1 - i / 4), t]);
    return pts.map(([z, y]) => [z, Math.max(y, fl)]);
  };
  const glassBase = x => { const b = yb(x), t = yt(x); return hw(x) - 0.02 - Math.min(R(x), (t - b) * 0.4) - 0.035; };
  // glass house half section at x
  const glass = x => {
    const base = yt(x) - 0.004, top = Math.max(base + 0.0005, roofY(x)), h = top - base;
    const gb = glassBase(x), gt = gb - 0.2 * Math.min(1, h / 0.6), rg = Math.min(0.1, h * 0.45);
    const pts = [];
    for (let i = 0; i <= 6; i++) { const k = i / 6; pts.push([lerp(gb, gt, k), lerp(base, top - rg, k)]); }
    for (let i = 1; i <= 6; i++) { const a = (Math.PI / 2) * i / 6; pts.push([gt - rg + rg * Math.cos(a), top - rg + rg * Math.sin(a)]); }
    for (let i = 1; i <= 4; i++) pts.push([(gt - rg) * (1 - i / 4), top]);
    return pts;
  };
  return { yb, yt, hw, R, floor, roofY, lower, glass, glassBase };
}

function stationsBetween(x0, x1, step, extra = []) {
  const n = Math.max(2, Math.ceil((x1 - x0) / step) + 1), out = [];
  for (let i = 0; i < n; i++) out.push(lerp(x0, x1, i / (n - 1)));
  for (const e of extra) if (e > x0 && e < x1) out.push(e);
  return [...new Set(out.map(v => Math.round(v * 1e5) / 1e5))].sort((a, b) => a - b);
}

// A surface from rows of points (one row per station). flip reverses the winding; offset pushes it outwards.
function gridGeo(rows, { flip = false, offset = 0, uv = 7 } = {}) {
  const nx = rows.length, ny = rows[0].length, pos = [], uvs = [], idx = [];
  rows.forEach(row => row.forEach(([x, y, z]) => { pos.push(x, y, z); uvs.push(x * uv, (y + Math.abs(z)) * uv); }));
  for (let i = 0; i < nx - 1; i++) for (let j = 0; j < ny - 1; j++) {
    const a = i * ny + j, b = (i + 1) * ny + j, c = (i + 1) * ny + j + 1, d = i * ny + j + 1;
    if (flip) idx.push(a, c, b, a, d, c); else idx.push(a, b, c, a, c, d);
  }
  const g = new BufferGeometry();
  g.setAttribute('position', new Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new Float32BufferAttribute(uvs, 2));
  g.setIndex(idx);
  g.computeVertexNormals();
  if (offset) {
    const p = g.attributes.position, n = g.attributes.normal;
    for (let i = 0; i < p.count; i++) p.setXYZ(i, p.getX(i) + n.getX(i) * offset, p.getY(i) + n.getY(i) * offset, p.getZ(i) + n.getZ(i) * offset);
    g.computeVertexNormals();
  }
  return g;
}
const rowsOf = (xs, half, i0, i1, side) => xs.map(x => half(x).slice(i0, i1 + 1).map(([z, y]) => [x, y, side * z]));
// the outline of a patch, as a thin dark line slightly outside the surface (panel gaps)
function outline(rows, side, lift, mat) {
  const nx = rows.length, ny = rows[0].length, pts = [];
  for (let j = 0; j < ny; j++) pts.push(rows[0][j]);
  for (let i = 1; i < nx; i++) pts.push(rows[i][ny - 1]);
  for (let j = ny - 2; j >= 0; j--) pts.push(rows[nx - 1][j]);
  for (let i = nx - 2; i > 0; i--) pts.push(rows[i][0]);
  const g = new BufferGeometry();
  g.setAttribute('position', new Float32BufferAttribute(pts.flatMap(([x, y, z]) => [x, y + lift * 0.3, z + side * lift]), 3));
  return new LineLoop(g, mat);
}
function capGeo(section, x, dir) {   // a flat end cap from a closed section [[z, y]...]
  const contour = section.map(([z, y]) => new Vector2(z, y));
  const tris = ShapeUtils.triangulateShape(contour, []), pos = [];
  for (const t of tris) for (const i of t) pos.push(x, section[i][1], section[i][0]);
  const g = new BufferGeometry();
  g.setAttribute('position', new Float32BufferAttribute(pos, 3));
  g.computeVertexNormals();
  const n = g.attributes.normal;
  if (n.count && Math.sign(n.getX(0)) !== dir) {
    const p = g.attributes.position.array;
    for (let i = 0; i < p.length; i += 9) for (let k = 0; k < 3; k++) { const t = p[i + 3 + k]; p[i + 3 + k] = p[i + 6 + k]; p[i + 6 + k] = t; }
    g.computeVertexNormals();
  }
  return g;
}
function canvasTex(w, h, draw, repeat) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new CanvasTexture(c);
  if (repeat) { t.wrapS = t.wrapT = RepeatWrapping; t.repeat.set(...repeat); }
  return t;
}
const glowTex = () => canvasTex(64, 64, (x, w) => {
  const g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.25, 'rgba(255,255,255,0.45)'); g.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = g; x.fillRect(0, 0, w, w);
});

/* ------------------------------------------------------------------ building the car */
function build(car) {
  const P = SPEC[car.model === 'air' ? 'air' : 'gravity'], S = shapeOf(P);
  const root = new Group(), body = new Group(), wheels = new Group();
  root.add(body, wheels);
  const parts = {}, textures = [];
  const part = (id, obj) => { obj.traverse(o => { if (o.isMesh) o.userData.part = id; }); (parts[id] = parts[id] || []).push(obj); return obj; };
  const shadowy = o => { o.traverse(m => { if (m.isMesh && !(m.material && m.material.transparent)) m.castShadow = true; }); return o; };

  // materials
  const [, paintHex, flake] = PAINT[car.paint] || [null, '#8a8f96', 0.6];
  const flakes = canvasTex(256, 256, (x, w, h) => {
    const img = x.createImageData(w, h);
    for (let i = 0; i < img.data.length; i += 4) { img.data[i] = 128 + (Math.random() - 0.5) * 120; img.data[i + 1] = 128 + (Math.random() - 0.5) * 120; img.data[i + 2] = 255; img.data[i + 3] = 255; }
    x.putImageData(img, 0, 0);
  }, [6, 6]);
  textures.push(flakes);
  const paintMat = () => new MeshPhysicalMaterial({
    color: paintHex, metalness: 0.15 + 0.55 * flake, roughness: 0.32 + 0.12 * (1 - flake), clearcoat: 1, clearcoatRoughness: 0.05,
    normalMap: flakes, normalScale: new Vector2(0.06 * flake, 0.06 * flake), envMapIntensity: 1.25,
  });
  const trimDef = TRIM[car.look] || TRIM.base;
  const trim = new MeshStandardMaterial({ color: trimDef[1], roughness: trimDef[2], metalness: trimDef[3] });
  const gloss = new MeshPhysicalMaterial({ color: '#070809', roughness: 0.12, metalness: 0.1, clearcoat: 1, clearcoatRoughness: 0.03 });
  const plastic = new MeshStandardMaterial({ color: '#15171a', roughness: 0.7, metalness: 0 });
  const glass = new MeshPhysicalMaterial({ color: '#05070a', roughness: 0.02, metalness: 0.2, transparent: true, opacity: 0.8, side: DoubleSide, depthWrite: false, envMapIntensity: 1.4 });
  const roofGlass = glass.clone(); roofGlass.opacity = 0.9;
  const inside = new MeshStandardMaterial({ color: INTERIOR[car.interior] || '#3a3d42', roughness: 0.78 });
  const cabin = new MeshStandardMaterial({ color: '#121316', roughness: 0.85 });
  const dark = new MeshStandardMaterial({ color: '#050506', roughness: 1 });
  const gap = new LineBasicMaterial({ color: '#030304', transparent: true, opacity: 0.85 });
  [trim, gloss, plastic, glass, roofGlass, inside, cabin, dark].forEach(m => { m.userData.shared = true; });
  const mats = { glass, roofGlass };
  const bodyPaint = paintMat();

  // lower body: a loft of cross-sections, with the wheel arches cut in and flat end caps
  const arches = [P.axF - P.a, P.axF + P.a, P.axR - P.a, P.axR + P.a].flatMap(v => [v - 0.002, v + 0.002]);
  const xs = stationsBetween(P.xT, P.xN, 0.03, arches);
  const ring = x => { const h = S.lower(x); return [...h, ...h.slice(1, -1).reverse().map(([z, y]) => [-z, y]), h[0]]; };
  body.add(part('car', new Mesh(gridGeo(xs.map(x => ring(x).map(([z, y]) => [x, y, z]))), bodyPaint)));
  const sec = x => { const h = S.lower(x); return [...h, ...h.slice(1, -1).reverse().map(([z, y]) => [-z, y])]; };
  body.add(part('car', new Mesh(capGeo(sec(P.xN), P.xN, 1), bodyPaint)));
  body.add(part('car', new Mesh(capGeo(sec(P.xT), P.xT, -1), bodyPaint)));
  // dark lower cladding, arch liners, a dark intake and rear diffuser
  for (const side of [-1, 1]) {
    const x0 = P.axR + P.a + 0.03, x1 = P.axF - P.a - 0.03;
    body.add(part('car', new Mesh(gridGeo(rowsOf(stationsBetween(x0, x1, 0.05), S.lower, LB.corner, LB.side + 2, side), { flip: side < 0, offset: 0.003 }), P.cladding ? plastic : gloss)));
    if (P.cladding) {
      for (const [a0, a1] of [[P.axF + P.a + 0.004, P.xN - 0.05], [P.xT + 0.05, P.axR - P.a - 0.004]]) {
        body.add(part('car', new Mesh(gridGeo(rowsOf(stationsBetween(a0, a1, 0.04), S.lower, LB.corner - 2, LB.side + 1, side), { flip: side < 0, offset: 0.003 }), plastic)));
      }
    }
  }
  for (const ax of [P.axF, P.axR]) {
    const liner = new Mesh(new CylinderGeometry(P.a - 0.004, P.a - 0.004, 2 * P.hwMax - 0.02, 40, 1, true, Math.PI / 2, Math.PI), dark);
    liner.rotation.x = Math.PI / 2; liner.position.set(ax, P.r, 0);
    body.add(liner);
  }
  const frontY = [S.yb(P.xN), S.yt(P.xN)], frontW = S.hw(P.xN);
  const intake = new Mesh(new RoundedBoxGeometry(0.01, 0.07, frontW * 0.95, 3, 0.03), gloss);
  intake.position.set(P.xN + 0.004, frontY[0] + 0.075, 0);
  body.add(part('car', intake));
  const tailY = [S.yb(P.xT), S.yt(P.xT)], tailW = S.hw(P.xT);
  const diffuser = new Mesh(new RoundedBoxGeometry(0.01, 0.12, tailW * 1.3, 3, 0.004), P.cladding ? plastic : gloss);
  diffuser.position.set(P.xT - 0.004, tailY[0] + 0.09, 0);
  body.add(part('car', diffuser));

  // glass house: windscreen, roof, rear glass, side windows, pillars, all from one smooth surface
  const gx = (x0, x1) => stationsBetween(x0, x1, 0.03);
  const ghPatch = (x0, x1, i0, i1, side, mat, id, offset = 0) => {
    const m = new Mesh(gridGeo(rowsOf(gx(x0, x1), S.glass, i0, i1, side), { flip: side < 0, offset }), mat);
    return id ? part(id, m) : m;
  };
  const roofMat = car.roof === 'metal' ? paintMat() : car.roof === 'carbon_fiber' ? gloss : roofGlass;
  mats.roof = roofMat;
  const rearGroup = new Group();   // liftgate or trunk lid
  const win = { f: [P.B + 0.05, P.A0 - 0.005], r: [P.C + 0.05, P.B - 0.05], q: [P.D0 + 0.005, P.C - 0.05] };
  for (const side of [-1, 1]) {
    body.add(ghPatch(P.D0, P.A0, 0, GH.trim, side, trim, 'car', 0.001));
    body.add(ghPatch(P.B - 0.05, P.B + 0.05, GH.trim, GH.pillar, side, gloss, 'car'));
    body.add(ghPatch(P.C - 0.05, P.C + 0.05, GH.trim, GH.pillar, side, gloss, 'car'));
    body.add(ghPatch(win.q[0], win.q[1], GH.trim, GH.pillar, side, glass, 'car'));
    body.add(ghPatch(P.D1, P.A0, GH.pillar, GH.roof, side, gloss, 'car'));
    body.add(ghPatch(P.A1, P.A0, GH.roof, GH.end, side, glass, 'roof'));
    body.add(ghPatch(P.D1, P.A1, GH.roof, GH.end, side, roofMat, 'roof'));
    if (P.rear === 'liftgate') {
      rearGroup.add(ghPatch(P.D0, P.D1, GH.pillar, GH.roof, side, gloss));
      rearGroup.add(ghPatch(P.D0, P.D1, GH.roof, GH.end, side, glass));
    } else {
      body.add(ghPatch(P.D0, P.D1, GH.pillar, GH.roof, side, gloss, 'car'));
      body.add(ghPatch(P.D0, P.D1, GH.roof, GH.end, side, glass, 'roof'));
    }
  }

  // cabin: floor at window height, dashboard with a screen, console, seats, steering wheel
  const fx = stationsBetween(P.D0 + 0.03, P.A0 - 0.03, 0.08);
  const floorRows = fx.map(x => [[x, S.yt(x) + 0.003, S.glassBase(x) - 0.01], [x, S.yt(x) + 0.003, -(S.glassBase(x) - 0.01)]]);
  body.add(new Mesh(gridGeo(floorRows), cabin));
  const dashW = 2 * S.glassBase(P.A0 - 0.3) - 0.12, dashY = S.yt(P.A0 - 0.2);
  const dash = new Mesh(new RoundedBoxGeometry(0.34, 0.13, dashW, 3, 0.05), cabin);
  dash.position.set(P.A0 - 0.26, dashY + 0.06, 0);
  const screenMat = new MeshStandardMaterial({ color: '#05070a', roughness: 0.15, metalness: 0.3, emissive: '#0c1624', emissiveIntensity: 1 });
  screenMat.userData.shared = true;
  const screen = new Mesh(new RoundedBoxGeometry(0.012, 0.09, dashW * 0.78, 2, 0.004), screenMat);
  screen.position.set(P.A0 - 0.4, dashY + 0.15, 0); screen.rotation.z = 0.35;
  const centre = new Mesh(new RoundedBoxGeometry(0.7, 0.1, 0.2, 3, 0.04), cabin);
  centre.position.set(P.rows[0] - 0.05, S.yt(P.rows[0]) + 0.05, 0);
  body.add(dash, screen, centre);
  const driver = car.drive_side === 'right' ? 1 : -1;
  const k = Math.min(1, Math.max(0.62, (P.yR - S.yt(P.rows[0])) / 0.62));
  const seats = {};
  const seat = (x, z, w, key) => {
    const g = new Group(), m = inside.clone();
    const add = (geo, px, py, pz = 0, rz = 0) => { const mesh = new Mesh(geo, m); mesh.position.set(px, py, pz); mesh.rotation.z = rz; g.add(mesh); };
    add(new RoundedBoxGeometry(0.46, 0.09, w * 0.78, 3, 0.035), 0, 0.045);
    for (const sd of [-1, 1]) add(new RoundedBoxGeometry(0.44, 0.13, w * 0.13, 3, 0.04), 0, 0.06, sd * w * 0.42);
    add(new RoundedBoxGeometry(0.1, 0.34, w * 0.8, 3, 0.045), -0.2, 0.23, 0, 0.16);
    for (const sd of [-1, 1]) add(new RoundedBoxGeometry(0.13, 0.3, w * 0.13, 3, 0.045), -0.19, 0.22, sd * w * 0.42, 0.16);
    add(new RoundedBoxGeometry(0.08, 0.11, w * 0.5, 3, 0.035), -0.245, 0.45, 0, 0.16);
    g.position.set(x, S.yt(x) + 0.004, z); g.scale.set(1, k, 1);
    seats[key] = m;
    body.add(part('seat:' + key, g));
  };
  const front = driver < 0 ? ['driver', 'passenger'] : ['passenger', 'driver'];
  seat(P.rows[0], -0.43, 0.52, front[0]); seat(P.rows[0], 0.43, 0.52, front[1]);
  const layout = car.model === 'air' ? '5_seat' : (car.seats || '5_seat');
  if (layout === '6_seat') { seat(P.rows[1], -0.43, 0.52, 'rear left'); seat(P.rows[1], 0.43, 0.52, 'rear right'); }
  else { seat(P.rows[1], -0.5, 0.44, 'rear left'); seat(P.rows[1], 0, 0.44, 'rear center'); seat(P.rows[1], 0.5, 0.44, 'rear right'); }
  if (P.rows[2] !== undefined && layout !== '5_seat') { seat(P.rows[2], -0.38, 0.46, 'third left'); seat(P.rows[2], 0.38, 0.46, 'third right'); }
  const wheelMat = new MeshStandardMaterial({ color: '#1a1b1e', roughness: 0.55 });
  const steer = new Group(), rim = new Mesh(new TorusGeometry(0.16, 0.018, 12, 48), wheelMat);
  rim.rotation.y = Math.PI / 2; steer.add(rim);
  for (const a of [Math.PI / 2, Math.PI * 7 / 6, -Math.PI / 6]) {
    const sp = new Mesh(new BoxGeometry(0.02, 0.14, 0.03), wheelMat);
    sp.rotation.x = a - Math.PI / 2; sp.position.set(0, Math.sin(a) * 0.07, Math.cos(a) * 0.07); steer.add(sp);
  }
  const hub = new Mesh(new CylinderGeometry(0.045, 0.045, 0.04, 20), wheelMat); hub.rotation.z = Math.PI / 2; steer.add(hub);
  steer.position.set(P.rows[0] + 0.42, S.yt(P.rows[0]) + 0.2 * k, driver * 0.43); steer.rotation.z = 0.38;
  body.add(part('wheel', steer));

  // doors: panels cut from the body surface, hinged at the front edge, each carrying its window
  const doors = {};
  const span = { f: [P.B + 0.006, Math.min(P.A0 - 0.01, P.axF - P.a - 0.05)], r: [Math.max(P.C - 0.02, P.axR + P.a + 0.05), P.B - 0.006] };
  for (const [sk, side] of [['l', -1], ['r', 1]]) {
    for (const row of ['f', 'r']) {
      const id = row + sk, [xr, xf] = span[row], dxs = stationsBetween(xr, xf, 0.035);
      const rows = rowsOf(dxs, S.lower, LB.side, LB.top, side);
      const edge = rows[rows.length - 1][Math.floor(rows[0].length / 2)];
      const pivot = new Vector3(xf, edge[1], edge[2]);
      const local = rs => rs.map(r => r.map(([x, y, z]) => [x - pivot.x, y - pivot.y, z - pivot.z]));
      const g = new Group(); g.position.copy(pivot);
      const panel = new Mesh(gridGeo(local(rows), { flip: side < 0, offset: 0.0025 }), paintMat());
      const liningMat = new MeshStandardMaterial({ color: INTERIOR[car.interior] || '#3a3d42', roughness: 0.8, side: BackSide });
      liningMat.userData.shared = true;
      const lining = new Mesh(gridGeo(local(rows), { flip: side < 0, offset: -0.045 }), liningMat);
      const pane = new Mesh(gridGeo(local(rowsOf(gx(win[row][0], win[row][1]), S.glass, GH.trim, GH.pillar, side)), { flip: side < 0 }), glass);
      const hx = xr + 0.2, hp = S.lower(hx)[LB.shoulder - 1];
      const handle = new Mesh(new RoundedBoxGeometry(0.17, 0.028, 0.02, 2, 0.009), trim);
      handle.position.set(hx - pivot.x, hp[1] - 0.05 - pivot.y, side * (hp[0] + 0.004) - pivot.z);
      g.add(panel, lining, pane, handle);
      const hole = new Mesh(gridGeo(rows, { flip: side < 0, offset: 0.0012 }), dark); hole.visible = false;
      body.add(part('door:' + id, shadowy(g)), hole, outline(rows, side, 0.004, gap));
      doors[id] = { g, pane, hole, side, drop: (P.yR - S.yt(xf)) * 0.95 };
    }
  }

  // frunk lid, hinged at the windscreen
  const hx0 = P.xN - P.noseR * 0.55, hx1 = P.A0 - 0.03, hxs = stationsBetween(hx0, hx1, 0.035);
  const hinge = new Vector3(hx1, S.yt(hx1), 0);
  const hood = new Group(); hood.position.copy(hinge);
  const frunkHole = new Group(); frunkHole.visible = false;
  for (const side of [-1, 1]) {
    const rows = rowsOf(hxs, S.lower, LB.shoulder + 3, LB.end, side);
    hood.add(new Mesh(gridGeo(rows.map(r => r.map(([x, y, z]) => [x - hinge.x, y - hinge.y, z])), { flip: side < 0, offset: 0.0025 }), paintMat()));
    frunkHole.add(new Mesh(gridGeo(rows, { flip: side < 0, offset: 0.0012 }), dark));
    body.add(outline(rows, side, 0.004, gap));
  }
  body.add(part('frunk', shadowy(hood)), frunkHole);

  // liftgate (hinged at the roof) or trunk lid (hinged behind the rear glass)
  const rearHole = new Group(); rearHole.visible = false;
  if (P.rear === 'liftgate') {
    const top = new Vector3(P.D1 + 0.02, S.roofY(P.D1), 0);
    rearGroup.position.copy(top);
    rearGroup.children.forEach(m => m.geometry.translate(-top.x, -top.y, 0));
    const lidSec = sec(P.xT).filter(([, y]) => y > 0.6);
    const order = [...lidSec.filter(([z]) => z >= 0).sort((a, b) => a[1] - b[1]), ...lidSec.filter(([z]) => z < 0).sort((a, b) => b[1] - a[1])];
    const lidCap = new Mesh(capGeo(order, P.xT - 0.003, -1), paintMat());
    lidCap.geometry.translate(-top.x, -top.y, 0);
    rearGroup.add(lidCap);
    rearHole.add(new Mesh(capGeo(order, P.xT - 0.0015, -1), dark));
    const seam = new BufferGeometry();
    seam.setAttribute('position', new Float32BufferAttribute(order.flatMap(([z, y]) => [P.xT - 0.005, y, z]), 3));
    body.add(new LineLoop(seam, gap));
  } else {
    const tx0 = P.xT + 0.14, tx1 = P.D0 - 0.03, txs = stationsBetween(tx0, tx1, 0.035);
    const piv = new Vector3(tx1, S.yt(tx1), 0);
    rearGroup.position.copy(piv);
    for (const side of [-1, 1]) {
      const rows = rowsOf(txs, S.lower, LB.shoulder + 3, LB.end, side);
      rearGroup.add(new Mesh(gridGeo(rows.map(r => r.map(([x, y, z]) => [x - piv.x, y - piv.y, z])), { flip: side < 0, offset: 0.0025 }), paintMat()));
      rearHole.add(new Mesh(gridGeo(rows, { flip: side < 0, offset: 0.0012 }), dark));
      body.add(outline(rows, side, 0.004, gap));
    }
  }
  body.add(part('rear', shadowy(rearGroup)), rearHole);

  // mirrors, folding backwards
  const mirrors = {};
  for (const [sk, side] of [['l', -1], ['r', 1]]) {
    const mx = P.A0 - 0.12, base = new Vector3(mx, S.yt(mx) + 0.045, side * (S.glassBase(mx) + 0.02));
    const g = new Group(); g.position.copy(base);
    const stalk = new Mesh(new RoundedBoxGeometry(0.07, 0.03, 0.13, 2, 0.012), gloss); stalk.position.set(-0.01, 0, side * 0.06);
    const housing = new Mesh(new SphereGeometry(0.1, 24, 16), paintMat()); housing.scale.set(0.95, 0.62, 1.05); housing.position.set(-0.03, 0.03, side * 0.19);
    const face = new Mesh(new CircleGeometry(0.085, 24), gloss); face.scale.set(1, 0.6, 1); face.rotation.y = -Math.PI / 2; face.position.set(-0.122, 0.03, side * 0.19);
    g.add(stalk, housing, face);
    body.add(part('mirrors', shadowy(g)));
    mirrors[sk] = g;
  }

  // lamps, with soft glow sprites when lit
  const lamps = { head: [], tail: [] };
  const glowMap = glowTex(); textures.push(glowMap);
  const addGlow = (parent, pos, scale) => {
    const s = new Sprite(new SpriteMaterial({ map: glowMap, color: '#ffffff', blending: AdditiveBlending, depthWrite: false, transparent: true, opacity: 0 }));
    s.position.copy(pos); s.scale.set(scale, scale * 0.5, 1); parent.add(s); return s;
  };
  for (const side of [-1, 1]) {
    const hm = new MeshPhysicalMaterial({ color: '#9aa1aa', roughness: 0.08, metalness: 0.9, clearcoat: 1, emissive: '#000000' });
    const h = new Mesh(new RoundedBoxGeometry(0.02, 0.045, 0.34, 3, 0.012), hm);
    const hpos = new Vector3(P.xN + 0.008, frontY[1] - 0.07, side * (frontW - 0.27));
    h.position.copy(hpos);
    body.add(part('lights', h));
    h.userData.glow = addGlow(body, hpos.clone().add(new Vector3(0.05, 0, 0)), 0.9);
    const tm = new MeshPhysicalMaterial({ color: '#3a080c', roughness: 0.1, metalness: 0.2, clearcoat: 1, emissive: '#000000' });
    const t = new Mesh(new RoundedBoxGeometry(0.02, 0.05, 0.36, 3, 0.012), tm);
    const tpos = new Vector3(P.xT - 0.008, tailY[1] - 0.13, side * (tailW - 0.24));
    const parent = P.rear === 'liftgate' ? rearGroup : body, rel = P.rear === 'liftgate' ? tpos.clone().sub(rearGroup.position) : tpos.clone();
    t.position.copy(rel);
    parent.add(part('lights', t));
    t.userData.glow = addGlow(parent, rel.clone().add(new Vector3(-0.05, 0, 0)), 0.9);
    lamps.head.push(h); lamps.tail.push(t);
  }

  // charge port on the left rear quarter, with a cable when plugged in
  const px = P.axR, pp = S.lower(px)[LB.shoulder - 2], size = 0.11;
  const portBase = new Vector3(px, pp[1] - 0.03, -(pp[0] + 0.004));
  const port = new Group(); port.position.set(portBase.x + size / 2, portBase.y, portBase.z);
  const portDoor = new Mesh(new RoundedBoxGeometry(size, size * 0.85, 0.008, 3, 0.02), paintMat()); portDoor.position.set(-size / 2, 0, -0.002);
  port.add(portDoor);
  const socket = new Mesh(new CylinderGeometry(size * 0.36, size * 0.36, 0.006, 28), dark); socket.rotation.x = Math.PI / 2; socket.position.copy(portBase);
  const ringMat = new MeshStandardMaterial({ color: '#202428', emissive: '#000000', roughness: 0.4 });
  const portRing = new Mesh(new TorusGeometry(size * 0.3, 0.006, 8, 32), ringMat); portRing.position.copy(portBase).add(new Vector3(0, 0, -0.002));
  const curve = new CatmullRomCurve3([
    portBase.clone().add(new Vector3(0, 0, -0.03)), portBase.clone().add(new Vector3(-0.06, -0.08, -0.2)),
    new Vector3(px - 0.15, 0.14, portBase.z - 0.5), new Vector3(px - 0.2, 0.025, portBase.z - 1.05), new Vector3(px - 0.25, 0.025, portBase.z - 1.7),
  ]);
  const cableMat = new MeshStandardMaterial({ color: '#1b1d20', roughness: 0.6 }); cableMat.userData.shared = true;
  const cable = new Mesh(new TubeGeometry(curve, 60, 0.017, 10, false), cableMat);
  const plugMat = new MeshStandardMaterial({ color: '#2a2d31', roughness: 0.45 }); plugMat.userData.shared = true;
  const plug = new Mesh(new CylinderGeometry(0.034, 0.03, 0.1, 18), plugMat);
  plug.rotation.x = Math.PI / 2; plug.position.copy(portBase).add(new Vector3(0, 0, -0.055));
  cable.visible = plug.visible = false;
  body.add(part('port', port), part('port', socket), part('port', portRing), part('port', cable), part('port', plug));

  // wheels: tire with tread, rim, hub and lug nuts, brake disc and caliper
  const tires = {};
  const [spokes, spokeW, rimHex] = RIMS[car.wheels] || [10, 0.05];
  const rimMat = new MeshPhysicalMaterial({ color: rimHex || '#b9bdc2', metalness: 0.95, roughness: 0.22, clearcoat: 0.6 });
  const rimDark = new MeshStandardMaterial({ color: '#16171a', metalness: 0.6, roughness: 0.45 });
  const discMat = new MeshStandardMaterial({ color: '#6d7075', metalness: 0.8, roughness: 0.42 });
  const caliperMat = new MeshStandardMaterial({ color: '#2b2e33', metalness: 0.4, roughness: 0.4 });
  [rimMat, rimDark, discMat, caliperMat].forEach(m => { m.userData.shared = true; });
  const tread = canvasTex(1024, 64, (x, w, h) => {
    x.fillStyle = '#ffffff'; x.fillRect(0, 0, w, h);
    x.fillStyle = '#000000';
    for (const v of [0.38, 0.5, 0.62]) x.fillRect(0, v * h - 1.5, w, 3);
    for (let i = 0; i < w; i += 16) { x.fillRect(i, 0.3 * h, 2, 0.4 * h); x.fillRect(i + 8, 0.42 * h, 2, 0.16 * h); }
  });
  textures.push(tread);
  const half = [[0.715, 0.43], [0.78, 0.48], [0.87, 0.5], [0.94, 0.48], [0.982, 0.43], [0.998, 0.35], [1.004, 0.18], [1.006, 0]];
  const tireProfile = [...half.map(([rr, y]) => [rr, -y]), ...half.slice(0, -1).reverse().map(([rr, y]) => [rr, y])].map(([rr, y]) => new Vector2(rr * P.r, y * 0.275));
  const rimR = P.r * 0.72;
  const spokeShape = () => {
    const sh = new Shape(), w0 = spokeW * 0.55, w1 = spokeW;
    sh.moveTo(0.07, -w0 / 2); sh.lineTo(rimR * 0.97, -w1 / 2); sh.lineTo(rimR * 0.97, w1 / 2); sh.lineTo(0.07, w0 / 2); sh.closePath();
    return sh;
  };
  const aeroShape = () => {
    const sh = new Shape(); sh.absarc(0, 0, rimR * 0.97, 0, Math.PI * 2, false);
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2, h = new Shape(), r0 = rimR * 0.55, r1 = rimR * 0.86, da = 0.16;
      h.moveTo(Math.cos(a - da) * r0, Math.sin(a - da) * r0); h.lineTo(Math.cos(a - da * 0.8) * r1, Math.sin(a - da * 0.8) * r1);
      h.lineTo(Math.cos(a + da * 0.8) * r1, Math.sin(a + da * 0.8) * r1); h.lineTo(Math.cos(a + da) * r0, Math.sin(a + da) * r0); h.closePath();
      sh.holes.push(h);
    }
    const hubHole = new Shape(); hubHole.absarc(0, 0, 0.078, 0, Math.PI * 2, true); sh.holes.push(hubHole);
    return sh;
  };
  const spokeGeo = spokes ? new ExtrudeGeometry(spokeShape(), { depth: 0.022, bevelEnabled: true, bevelThickness: 0.006, bevelSize: 0.005, bevelSegments: 2 }) : null;
  const aeroGeo = spokes ? null : new ExtrudeGeometry(aeroShape(), { depth: 0.016, bevelEnabled: true, bevelThickness: 0.005, bevelSize: 0.004, bevelSegments: 2, curveSegments: 48 });
  for (const [id, ax, side] of [['fl', P.axF, -1], ['fr', P.axF, 1], ['rl', P.axR, -1], ['rr', P.axR, 1]]) {
    const g = new Group(); g.position.set(ax, P.r, side * P.track);
    const tm = new MeshStandardMaterial({ color: '#151618', roughness: 0.9, bumpMap: tread, bumpScale: 2.5 });
    tm.userData.hl = 0.035;
    const tire = new Mesh(new LatheGeometry(tireProfile, 72), tm); tire.rotation.x = Math.PI / 2;
    const barrel = new Mesh(new CylinderGeometry(rimR * 0.98, rimR * 0.98, 0.23, 48, 1, true), rimDark); barrel.rotation.x = Math.PI / 2;
    const backing = new Mesh(new CircleGeometry(rimR * 0.98, 48), dark); backing.position.z = side * 0.02; if (side < 0) backing.rotation.y = Math.PI;
    const lip = new Mesh(new TorusGeometry(rimR, 0.014, 10, 72), rimMat); lip.position.z = side * 0.118;
    const disc = new Mesh(new CylinderGeometry(rimR * 0.8, rimR * 0.8, 0.028, 48), discMat); disc.rotation.x = Math.PI / 2; disc.position.z = side * 0.04;
    const caliper = new Mesh(new RoundedBoxGeometry(0.07, rimR * 0.62, 0.07, 3, 0.02), caliperMat);
    const ca = ax > 0 ? Math.PI * 0.72 : Math.PI * 0.28;
    caliper.position.set(Math.cos(ca) * rimR * 0.66, Math.sin(ca) * rimR * 0.66, side * 0.055); caliper.rotation.z = ca - Math.PI / 2;
    g.add(tire, barrel, backing, lip, disc, caliper);
    const faceZ = side * 0.1;
    if (spokes) {
      for (let i = 0; i < spokes; i++) {
        const sp = new Mesh(spokeGeo, rimMat); sp.rotation.z = (i / spokes) * Math.PI * 2; sp.position.z = faceZ - (side < 0 ? 0.022 : 0); g.add(sp);
      }
    } else {
      const d2 = new Mesh(aeroGeo, rimMat); d2.position.z = faceZ - (side < 0 ? 0.016 : 0); g.add(d2);
    }
    const hubM = new Mesh(new CylinderGeometry(0.078, 0.082, 0.04, 32), rimMat); hubM.rotation.x = Math.PI / 2; hubM.position.z = side * 0.108; g.add(hubM);
    for (let i = 0; i < 5; i++) {
      const a = (i / 5) * Math.PI * 2, nut = new Mesh(new CylinderGeometry(0.011, 0.011, 0.02, 12), rimDark);
      nut.rotation.x = Math.PI / 2; nut.position.set(Math.cos(a) * 0.046, Math.sin(a) * 0.046, side * 0.13); g.add(nut);
    }
    const capM = new Mesh(new CylinderGeometry(0.03, 0.03, 0.012, 24), rimDark); capM.rotation.x = Math.PI / 2; capM.position.z = side * 0.134; g.add(capM);
    wheels.add(part('tire:' + id, shadowy(g)));
    tires[id] = tm;
  }

  shadowy(body);
  return { root, body, parts, doors, hood, frunkHole, rear: rearGroup, rearHole, mirrors, lamps, seats, wheelMat, ringMat, cable, plug, port, tires, mats, textures, spec: P };
}

/* ------------------------------------------------------------------ the studio: reflections */
function studio() {
  const s = new Scene();
  const sky = new SphereGeometry(30, 32, 16), col = [];
  const p = sky.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const c = new Color('#121417').lerp(new Color('#6b7483'), smooth((p.getY(i) + 6) / 36));
    col.push(c.r, c.g, c.b);
  }
  sky.setAttribute('color', new Float32BufferAttribute(col, 3));
  s.add(new Mesh(sky, new MeshBasicMaterial({ side: BackSide, vertexColors: true })));
  const box = (w, h, pos, k) => {
    const m = new Mesh(new PlaneGeometry(w, h), new MeshBasicMaterial({ color: new Color(k, k, k), side: DoubleSide }));
    m.position.set(...pos); m.lookAt(0, 0.8, 0); s.add(m);
  };
  box(14, 3, [0, 10, 0], 9);            // long overhead softbox
  box(10, 2.2, [1, 4, 10], 5);          // right side strip
  box(10, 2.2, [1, 4, -10], 5);         // left side strip
  box(6, 3.5, [-11, 3.5, 0], 3);        // rim light behind
  box(6, 3, [11, 3, 3], 3.5);           // front
  box(16, 1.2, [0, 1.2, -12], 1.6);     // low strip for the lower body
  box(16, 1.2, [0, 1.2, 12], 1.6);
  return s;
}

/* ------------------------------------------------------------------ reading the car's state */
const WIN_OPEN = {
  fully_closed: 0, hard_stop_up: 0, anticlatter_position: 0.06, vent_drop_position: 0.1, short_drop_position: 0.1,
  above_short_drop_position: 0.08, between_fully_closed_and_short_drop_down: 0.08, below_short_drop_position: 0.4,
  between_short_drop_down_and_fully_open: 0.5, long_drop_position: 0.6, fully_open: 1, hard_stop_down: 1,
};
const doorOpen = v => ['open', 'ajar', 'close_error'].includes(v) ? 1 : 0;
const doorText = v => ({ open: 'Open', ajar: 'Not fully shut', close_error: "Didn't close", closed: 'Closed' }[v] || 'Not reported');
const winText = v => {
  if (v == null || /unknown/.test(v)) return 'Not reported';
  const o = WIN_OPEN[v];
  return o === undefined ? v.replace(/_/g, ' ') : o === 0 ? 'Closed' : o >= 0.95 ? 'Open' : o > 0.3 ? 'Partly open' : 'Slightly open';
};
const seatLevel = text => {
  const out = {};
  for (const bit of String(text || '').split(',')) { const [kind, level] = bit.trim().split(' '); if (kind && level) out[kind] = level; }
  return out;
};
function targets(s) {
  const t = {};
  for (const id of Object.keys(DOOR_KEY)) {
    t['door:' + id] = doorOpen((s.doors || {})[DOOR_KEY[id] + ' door']);
    t['win:' + id] = WIN_OPEN[(s.windows || {})[DOOR_KEY[id] + ' window']] || 0;
  }
  t.hood = doorOpen((s.doors || {}).frunk);
  t.rear = doorOpen((s.doors || {}).liftgate);
  t.port = ['open', 'ajar'].includes(s.port_door) || (s.charge_state && !['not_connected', 'unknown'].includes(s.charge_state)) ? 1 : 0;
  const m = s.mirrors || [];
  t['mirror:l'] = m[0] === 'folded_in' ? 1 : 0;
  t['mirror:r'] = m[1] === 'folded_in' ? 1 : 0;
  t.ride = RIDE[s.ride_height] || 0;
  return t;
}

/* ------------------------------------------------------------------ the viewer */
const VIEWS = {
  car: [[7.9, 2.9, -8.2], [0, 0.72, 0]],
  left: [[0.2, 1.6, -9.2], [-0.1, 0.8, 0]],
  top: [[-0.3, 9.8, -1.6], [-0.3, 0.95, 0]],
  port: [[-4.4, 1.5, -4.4], [-1.5, 0.85, -0.9]],
  front: [[7.8, 2.8, -2.6], [0.9, 0.8, 0]],
  rear: [[-7.4, 2.8, -3.5], [-1.4, 0.9, 0]],
  tireF: [[5.2, 1.1, -5.4], [1.4, 0.5, -0.9]],
};
const VIEW_FOR = { car: 'car', doors: 'left', tires: 'tireF', seats: 'top', port: 'port', frunk: 'front', lights: 'front', rear: 'rear', mirrors: 'front' };

export function mount(el, s, car, fmt) {
  const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const small = Math.min(window.innerWidth, window.innerHeight) < 700;
  el.innerHTML = `
    <div class="c3-wrap">
      <div class="c3-stage">
        <canvas class="c3-canvas" role="img" aria-label="3D model of your car"></canvas>
        <p class="c3-hint small">Drag to turn · tap a part</p>
        <div class="c3-tools"><button type="button" data-c3="inside" aria-pressed="false">See inside</button><button type="button" data-c3="reset">Reset view</button></div>
      </div>
      <div class="c3-info" aria-live="polite"></div>
    </div>
    <div class="c3-parts" role="toolbar" aria-label="Show a part of the car"></div>`;
  const stage = el.querySelector('.c3-stage'), canvas = el.querySelector('canvas'), info = el.querySelector('.c3-info');
  const partsBar = el.querySelector('.c3-parts');

  let renderer;
  try {
    renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: small ? 'low-power' : 'high-performance' });
  } catch (e) {
    stage.innerHTML = '<p class="muted" style="padding:20px">This browser can\'t show the 3D car (WebGL is turned off or not supported).</p>';
    return { update() {}, dispose() {} };
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, small ? 1.75 : 2));
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.toneMapping = ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.3;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFSoftShadowMap;
  const scene = new Scene();
  const pmrem = new PMREMGenerator(renderer);
  const envScene = studio();
  const envTex = pmrem.fromScene(envScene, 0.015).texture;
  envScene.traverse(o => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
  scene.environment = envTex;
  const keyLight = new DirectionalLight('#ffffff', 2.2);
  keyLight.position.set(0.8, 10, 0.5); keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(small ? 1024 : 2048, small ? 1024 : 2048);
  Object.assign(keyLight.shadow.camera, { left: -3.6, right: 3.6, top: 3.6, bottom: -3.6, near: 2, far: 16 });
  keyLight.shadow.bias = -0.0004; keyLight.shadow.normalBias = 0.02;
  scene.add(keyLight, new HemisphereLight('#b9c3d2', '#20242a', 0.7));
  // floor: fades into the page, catches the shadow, with a soft dark patch right under the car
  const fade = canvasTex(256, 256, (x, w) => { const g = x.createRadialGradient(128, 128, 20, 128, 128, 128); g.addColorStop(0, '#ffffff'); g.addColorStop(0.6, '#808080'); g.addColorStop(1, '#000000'); x.fillStyle = g; x.fillRect(0, 0, w, w); });
  const floor = new Mesh(new CircleGeometry(9, 72), new MeshStandardMaterial({ color: '#191c21', roughness: 0.42, metalness: 0.1, transparent: true, alphaMap: fade, envMapIntensity: 0.6 }));
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);
  const ao = canvasTex(128, 128, (x, w) => { const g = x.createRadialGradient(64, 64, 6, 64, 64, 64); g.addColorStop(0, 'rgba(0,0,0,0.85)'); g.addColorStop(0.5, 'rgba(0,0,0,0.5)'); g.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = g; x.fillRect(0, 0, w, w); });
  const aoMesh = new Mesh(new PlaneGeometry(6.2, 2.9), new MeshBasicMaterial({ map: ao, transparent: true, depthWrite: false }));
  aoMesh.rotation.x = -Math.PI / 2; aoMesh.position.y = 0.003; scene.add(aoMesh);

  const camera = new PerspectiveCamera(26, 1, 0.1, 80);
  const controls = new OrbitControls(camera, canvas);
  Object.assign(controls, { enableDamping: true, dampingFactor: 0.09, enablePan: false, enableZoom: false, rotateSpeed: 0.75, minPolarAngle: 0.05, maxPolarAngle: 1.52 });
  canvas.style.touchAction = 'pan-y';   // on phones a vertical swipe still scrolls the page

  let car3 = null, carKeyNow = '', state = s, config = car || {}, selected = 'car', hovered = null, xray = false;
  const anim = {};
  let raf = 0, last = 0, tween = null, visible = true;
  const carKey = c => [c.model, c.paint, c.look, c.wheels, c.interior, c.roof, c.seats, c.drive_side].join('|');

  function rebuild() {
    if (car3) { scene.remove(car3.root); disposeTree(car3.root); car3.textures.forEach(t => t.dispose()); }
    car3 = build(config);
    scene.add(car3.root);
    carKeyNow = carKey(config);
    for (const [id, v] of Object.entries(targets(state))) anim[id] = { v, t: v };
    apply(0);
    buildBar();
  }

  function buildBar() {
    const rearName = car3.spec.rear === 'trunk' ? 'Trunk' : 'Liftgate';
    const items = [['car', 'Car'], ['doors', 'Doors & windows'], ['tires', 'Tires'], ['seats', 'Seats'], ['port', 'Charge port'],
      ['frunk', 'Frunk'], ['rear', rearName], ['lights', 'Lights'], ['mirrors', 'Mirrors']];
    partsBar.innerHTML = items.map(([id, label]) => `<button type="button" data-part="${id}" aria-pressed="${id === selected}">${label}</button>`).join('');
  }

  function apply(dt) {
    let moving = false;
    const k = dt ? 1 - Math.exp(-dt * 7) : 1;
    for (const a of Object.values(anim)) {
      if (reduce) a.v = a.t;
      else if (Math.abs(a.t - a.v) > 0.0005) { a.v += (a.t - a.v) * k; moving = true; } else a.v = a.t;
    }
    const c = car3;
    for (const [id, d] of Object.entries(c.doors)) {
      const o = anim['door:' + id].v;
      d.g.rotation.y = d.side * 1.05 * o;
      d.pane.position.y = -anim['win:' + id].v * d.drop;
      d.hole.visible = o > 0.02;
    }
    c.hood.rotation.z = anim.hood.v * 0.6;
    c.frunkHole.visible = anim.hood.v > 0.02;
    c.rear.rotation.z = -anim.rear.v * (c.spec.rear === 'liftgate' ? 1.2 : 0.9);
    c.rearHole.visible = anim.rear.v > 0.02;
    c.port.rotation.y = -anim.port.v * 1.75;
    c.mirrors.l.rotation.y = anim['mirror:l'].v * 1.1;
    c.mirrors.r.rotation.y = -anim['mirror:r'].v * 1.1;
    c.body.position.y = anim.ride.v;
    return moving;
  }

  function setGlow(m, color, intensity) { m.userData.glow = intensity; m.emissive.set(color); m.emissiveIntensity = intensity; }

  function glowAll(time) {
    const c = car3, st = state || {}, on = st.lights_on || [];
    const hazards = on.includes('hazard lights'), blink = hazards && Math.floor(time / 450) % 2 === 0, heads = on.includes('headlights');
    const lamp = (mesh, color, intensity) => {
      setGlow(mesh.material, color, intensity);
      const sp = mesh.userData.glow; sp.material.color.set(color); sp.material.opacity = Math.min(1, intensity / 2.5);
    };
    c.lamps.head.forEach(m => lamp(m, blink ? AMBER : '#ffffff', blink ? 2.6 : heads ? 2.8 : 0));
    c.lamps.tail.forEach(m => lamp(m, blink ? AMBER : '#ff2424', blink ? 2.6 : heads ? 2 : 0));
    const seats = st.seats || {}, lvl = { low: 0.32, medium: 0.58, high: 0.9 };
    for (const [key, m] of Object.entries(c.seats)) {
      const lv = seatLevel(seats[key]);
      if (lv.heat) setGlow(m, HEAT, lvl[lv.heat] || 0.5); else if (lv.cool) setGlow(m, COOL, lvl[lv.cool] || 0.5); else setGlow(m, '#000000', 0);
    }
    const wh = { 1: 0.35, 2: 0.6, 3: 0.9 }[String(st.wheel_heat || '').replace('level_', '')];
    setGlow(c.wheelMat, HEAT, wh || 0);
    const charging = st.charge_state === 'charging', plugged = st.charge_state && !['not_connected', 'unknown'].includes(st.charge_state);
    setGlow(c.ringMat, charging ? '#5CC99A' : ACCENT, charging ? 1.2 + Math.sin(time / 380) * 0.8 : plugged ? 1.2 : 0);
    c.cable.visible = c.plug.visible = !!plugged;
    const warn = st.tire_warn || [], broken = st.tire_sensor || [];
    for (const [id, m] of Object.entries(c.tires)) setGlow(m, AMBER, warn.includes(TIRE_WARN[id]) || broken.includes(TIRE_WARN[id]) ? 0.45 : 0);
    const mark = [hovered, selected].filter(Boolean);
    for (const [id, list] of Object.entries(c.parts)) {
      if (id === 'car' || id === 'roof') continue;
      const lit = mark.some(m => m === id || (m === 'doors' && id.startsWith('door:')) || (m === 'tires' && id.startsWith('tire:')) || (m === 'seats' && id.startsWith('seat:')));
      for (const obj of list) obj.traverse(o => {
        if (!o.isMesh || !o.material || o.material.userData.shared || !o.material.emissive) return;
        const mm = o.material;
        if ((mm.userData.glow || 0) >= 0.05) return;
        if (lit) { mm.emissive.set(ACCENT); mm.emissiveIntensity = mm.userData.hl || 0.14; } else { mm.emissive.set('#000000'); mm.emissiveIntensity = 0; }
      });
    }
    const see = xray || ['seats', 'wheel', 'roof'].includes(selected) || String(selected).startsWith('seat:');
    const rm = c.mats.roof, glassRoof = rm === c.mats.roofGlass, want = see || glassRoof;
    if (rm.transparent !== want) { rm.transparent = want; rm.needsUpdate = true; }
    rm.opacity = see ? 0.1 : glassRoof ? 0.9 : 1;
    rm.depthWrite = !want;
    c.mats.glass.opacity = see ? 0.18 : 0.8;
    return hazards || charging;
  }

  function frame(now) {
    raf = 0;
    const dt = last ? Math.min(0.1, (now - last) / 1000) : 0;
    last = now;
    let busy = apply(dt);
    if (tween) {
      const t = Math.min(1, (now - tween.start) / tween.ms), e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      camera.position.lerpVectors(tween.p0, tween.p1, e); controls.target.lerpVectors(tween.t0, tween.t1, e);
      if (t >= 1) tween = null; else busy = true;
    }
    busy = controls.update() || busy;
    const live = glowAll(now);
    renderer.render(scene, camera);
    if ((busy || live) && visible) raf = requestAnimationFrame(frame); else last = 0;
  }
  const kick = () => { if (!raf) raf = requestAnimationFrame(frame); };

  function fit() {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = w / h < 1.25 ? 34 : 26;
    const panel = getComputedStyle(info).position === 'absolute' ? info.offsetWidth + 24 : 0;
    if (panel && w > panel * 2) camera.setViewOffset(w, h, panel / 2, 0, w, h); else camera.clearViewOffset();
    camera.updateProjectionMatrix();
    kick();
  }

  function goTo(view, instant) {
    const [pos, tgt] = VIEWS[view] || VIEWS.car, sc = car3 && car3.spec === SPEC.air ? 0.96 : 1;
    const p1 = new Vector3(...pos), t1 = new Vector3(...tgt);
    p1.sub(t1).multiplyScalar(sc * (camera.aspect < 1.25 && ['car', 'front', 'rear', 'left'].includes(view) ? 0.86 : 1)).add(t1);
    if (instant || reduce) { camera.position.copy(p1); controls.target.copy(t1); controls.update(); kick(); return; }
    tween = { start: performance.now(), ms: 750, p0: camera.position.clone(), t0: controls.target.clone(), p1, t1 };
    kick();
  }

  function select(id, moveCamera = true) {
    selected = id;
    partsBar.querySelectorAll('button').forEach(b => {
      const g = b.dataset.part;
      b.setAttribute('aria-pressed', String(g === id || (g === 'doors' && id.startsWith('door:')) || (g === 'tires' && id.startsWith('tire:')) || (g === 'seats' && (id.startsWith('seat:') || id === 'wheel'))));
    });
    info.innerHTML = describe(id, state || {}, config, car3.spec, fmt);
    if (moveCamera) goTo(VIEW_FOR[id] || 'car');
    kick();
  }

  const ray = new Raycaster(), ptr = new Vector2();
  let down = null;
  function hit(ev) {
    const r = canvas.getBoundingClientRect();
    ptr.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ptr, camera);
    for (const h of ray.intersectObject(car3.root, true)) {
      if (!h.object.isMesh) continue;
      let shown = true;
      for (let q = h.object; q; q = q.parent) if (!q.visible) shown = false;
      if (shown && h.object.userData.part) return h.object.userData.part;
    }
    return null;
  }
  const onDown = ev => { down = { x: ev.clientX, y: ev.clientY, t: performance.now() }; };
  const onUp = ev => {
    if (!down) return;
    const moved = Math.hypot(ev.clientX - down.x, ev.clientY - down.y), quick = performance.now() - down.t < 600;
    down = null;
    if (moved < 7 && quick) select(hit(ev) || 'car', false);
  };
  let hoverRaf = 0;
  const onMove = ev => {
    if (ev.pointerType !== 'mouse' || down || hoverRaf) return;
    hoverRaf = requestAnimationFrame(() => {
      hoverRaf = 0;
      const id = hit(ev), show = id && id !== 'car' && id !== 'roof' ? id : null;
      canvas.style.cursor = id ? 'pointer' : 'grab';
      if (show !== hovered) { hovered = show; kick(); }
    });
  };
  const onLeave = () => { if (hovered) { hovered = null; kick(); } };
  canvas.addEventListener('pointerdown', onDown);
  canvas.addEventListener('pointerup', onUp);
  canvas.addEventListener('pointermove', onMove);
  canvas.addEventListener('pointerleave', onLeave);
  controls.addEventListener('change', kick);
  const onClick = ev => {
    const b = ev.target.closest('button');
    if (!b) return;
    if (b.dataset.part) select(b.dataset.part);
    else if (b.dataset.c3 === 'reset') { xray = false; el.querySelector('[data-c3="inside"]').setAttribute('aria-pressed', 'false'); select('car'); }
    else if (b.dataset.c3 === 'inside') { xray = !xray; b.setAttribute('aria-pressed', String(xray)); kick(); }
  };
  el.addEventListener('click', onClick);
  const ro = new ResizeObserver(fit); ro.observe(stage);
  const io = new IntersectionObserver(es => { visible = es.some(e => e.isIntersecting) && document.visibilityState !== 'hidden'; if (visible) kick(); });
  io.observe(stage);
  const onVis = () => { visible = document.visibilityState !== 'hidden'; if (visible) kick(); };
  document.addEventListener('visibilitychange', onVis);

  function label() {
    const st = state || {}, open = (st.open || []).length;
    canvas.setAttribute('aria-label', `3D model of your ${fmt.carName(config, st)}${PAINT[config.paint] ? ' in ' + PAINT[config.paint][0] : ''}: ` +
      `${st.locked ? 'locked' : 'unlocked'}, ${open ? (st.open || []).join(', ') + ' open' : 'everything closed'}. Use the buttons below the picture to see each part.`);
  }

  rebuild();
  fit();
  goTo('car', true);
  select('car', false);
  label();

  return {
    update(s2, car2) {
      state = s2 || state;
      if (car2) config = car2;
      if (carKey(config) !== carKeyNow) rebuild();
      else for (const [id, v] of Object.entries(targets(state))) (anim[id] = anim[id] || { v, t: v }).t = v;
      info.innerHTML = describe(selected, state || {}, config, car3.spec, fmt);
      label();
      kick();
    },
    dispose() {
      cancelAnimationFrame(raf); cancelAnimationFrame(hoverRaf);
      ro.disconnect(); io.disconnect();
      document.removeEventListener('visibilitychange', onVis);
      el.removeEventListener('click', onClick);
      controls.dispose();
      if (car3) { disposeTree(car3.root); car3.textures.forEach(t => t.dispose()); }
      disposeTree(scene);
      envTex.dispose(); pmrem.dispose(); renderer.dispose();
      el.innerHTML = '';
    },
  };
}

function disposeTree(root) {
  const seen = new Set();
  root.traverse(o => {
    if (o.geometry && !seen.has(o.geometry)) { seen.add(o.geometry); o.geometry.dispose(); }
    const ms = o.material ? (Array.isArray(o.material) ? o.material : [o.material]) : [];
    for (const m of ms) if (!seen.has(m)) { seen.add(m); if (m.map) m.map.dispose(); if (m.alphaMap) m.alphaMap.dispose(); m.dispose(); }
  });
}

/* ------------------------------------------------------------------ the details panel */
function describe(id, s, car, spec, f) {
  const row = (k, v, cls = '') => `<div><span>${f.esc(k)}</span><span class="${cls}">${v}</span></div>`;
  const panel = (title, rows, note = '') => `<h3>${f.esc(title)}</h3><div class="kv">${rows.join('')}</div>${note ? `<p class="small faint">${note}</p>` : ''}`;
  const nice = t => f.esc(f.cap(f.words(t || 'unknown')));
  const rearName = spec.rear === 'trunk' ? 'Trunk' : 'Liftgate';
  const [kind, which] = id.split(':');
  const doors = s.doors || {}, windows = s.windows || {};
  const doorRow = d => {
    const dv = doors[DOOR_KEY[d] + ' door'], wv = windows[DOOR_KEY[d] + ' window'];
    const bad = doorOpen(dv) || (WIN_OPEN[wv] || 0) > 0;
    return row(f.cap(DOOR_KEY[d]), `${doorText(dv)} · window ${winText(wv).toLowerCase()}`, bad ? 'warn' : '');
  };
  if (kind === 'door') return panel(`${f.cap(DOOR_KEY[which])} door`, [row('Door', doorText(doors[DOOR_KEY[which] + ' door'])), row('Window', winText(windows[DOOR_KEY[which] + ' window'])), row('Car', s.locked ? 'Locked' : 'Unlocked', s.locked ? 'good' : 'warn')]);
  if (kind === 'doors') return panel('Doors & windows', [row('Car', s.locked ? 'Locked' : 'Unlocked', s.locked ? 'good' : 'warn'), ...['fl', 'fr', 'rl', 'rr'].map(doorRow)]);
  const tireNames = { fl: 'Front left', fr: 'Front right', rl: 'Rear left', rr: 'Rear right' };
  const tireRow = t => {
    const bad = (s.tire_warn || []).includes(TIRE_WARN[t]), broken = (s.tire_sensor || []).includes(TIRE_WARN[t]);
    return row(tireNames[t], `${f.press((s.tires || {})[t])} ${f.pU()}${bad ? ' · warning' : ''}${broken ? ' · sensor fault' : ''}`, bad || broken ? 'warn' : '');
  };
  if (kind === 'tire') return panel(`${tireNames[which]} tire`, [tireRow(which)], 'Pressure as the car last reported it.');
  if (kind === 'tires') return panel('Tires', ['fl', 'fr', 'rl', 'rr'].map(tireRow), `Wheels: ${nice(car.wheels)}`);
  if (kind === 'seat' || kind === 'seats' || kind === 'wheel') {
    const seats = s.seats || {}, feat = car.features || {};
    const names = ['driver', 'passenger', 'rear left', 'rear center', 'rear right'];
    const rows = names.filter(n => kind !== 'seat' || n === which).map(n => {
      const lv = seatLevel(seats[n]);
      return row(f.cap(n), lv.heat || lv.cool ? [lv.heat && `heat ${lv.heat}`, lv.cool && `cooling ${lv.cool}`].filter(Boolean).join(', ') : 'Off', lv.heat || lv.cool ? 'accent' : '');
    });
    if (kind === 'seat' && which.startsWith('third')) rows.push(row('Third row', 'No heating reported'));
    const wl = String(s.wheel_heat || '').replace('level_', '');
    rows.push(row('Steering wheel', /^[123]$/.test(wl) ? `Heat level ${wl}` : feat.wheel_heat === false ? 'No heating' : 'Off', /^[123]$/.test(wl) ? 'accent' : ''));
    const has = [feat.front_heat && 'heated front seats', feat.front_cool && 'cooled front seats', feat.rear_heat && 'heated second row', feat.wheel_heat && 'heated steering wheel'].filter(Boolean);
    const layout = { '5_seat': '5 seats', '6_seat': '6 seats', '7_seat': '7 seats' }[car.model === 'air' ? '5_seat' : car.seats] || 'Seats';
    return panel(kind === 'seat' ? `${f.cap(which)} seat` : kind === 'wheel' ? 'Steering wheel' : 'Seats', rows,
      `${layout}, ${nice(car.interior)} interior${has.length ? '. Your car has ' + has.join(', ') : ''}. Orange means heating, blue means cooling.`);
  }
  if (kind === 'port') {
    const cs = s.charge_state, charging = cs === 'charging';
    const rows = [row('Charging', nice(cs), charging ? 'good' : ''), row('Port door', doorText(s.port_door)), row('Battery', `${f.pct(s.soc)} · limit ${f.pct(s.limit)}`)];
    if (charging) rows.push(row('Power', `${f.num(s.charge_kw, 1)} kW`), row('Time left', s.minutes_left ? `${Math.floor(s.minutes_left / 60)}h ${s.minutes_left % 60}m` : '–'));
    return panel('Charge port', rows, 'Shown on the left rear of the model; your car\'s port may be elsewhere.');
  }
  if (kind === 'frunk') return panel('Frunk', [row('Frunk', doorText(doors.frunk), doorOpen(doors.frunk) ? 'warn' : '')], doors.frunk == null ? 'Your car doesn\'t report the frunk right now.' : '');
  if (kind === 'rear') return panel(rearName, [row(rearName, doorText(doors.liftgate), doorOpen(doors.liftgate) ? 'warn' : '')], doors.liftgate == null ? `Your car doesn't report the ${rearName.toLowerCase()} right now.` : '');
  if (kind === 'lights') {
    const on = s.lights_on || [];
    return panel('Lights', [row('Headlights', on.includes('headlights') ? 'On' : 'Off', on.includes('headlights') ? 'warn' : ''), row('Hazard lights', on.includes('hazard lights') ? 'On' : 'Off', on.includes('hazard lights') ? 'warn' : '')]);
  }
  if (kind === 'mirrors') {
    const m = s.mirrors || [], t = v => ({ folded_in: 'Folded in', folded_out: 'Out', idle: 'Out' }[v] || 'Not reported');
    return panel('Mirrors', [row('Left', t(m[0])), row('Right', t(m[1]))], 'They fold in when the car locks, if that is set in the car.');
  }
  if (kind === 'roof') {
    return panel('Cabin', [row('Inside', f.temp(s.inside_c)), row('Outside', f.temp(s.outside_c)), row('Climate', s.hvac === 'off' || !s.hvac ? 'Off' : nice(s.hvac)),
      row('Keep Climate', ['enabled', 'pet_mode_on'].includes(s.keep_climate) ? (s.keep_climate === 'pet_mode_on' ? 'Pet mode on' : 'On') : 'Off'), row('Roof', nice(car.roof))]);
  }
  const paint = PAINT[car.paint];
  const layout = { '5_seat': '5', '6_seat': '6', '7_seat': '7' }[car.model === 'air' ? '5_seat' : car.seats];
  return panel(f.carName(car, s), [
    row('Paint', paint ? f.esc(paint[0]) : nice(car.paint)), row('Trim', f.esc((TRIM[car.look] || [nice(car.look)])[0])),
    row('Wheels', nice(car.wheels)), row('Interior', nice(car.interior)), row('Seats', layout || '–'),
    row('Doors', s.locked ? 'Locked' : 'Unlocked', s.locked ? 'good' : 'warn'),
    row('Open now', (s.open || []).length ? f.esc(f.cap((s.open || []).join(', '))) : 'Nothing', (s.open || []).length ? 'warn' : 'good'),
    row('Ride height', nice(s.ride_height)),
  ], 'A generic model in your car\'s colours and layout, not an exact copy. Tap a part, or use the buttons below.');
}
