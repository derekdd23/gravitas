/* Gravitas: the 3D car on the Overview.

   A stylised SUV (Gravity) or sedan (Air) built in code, no model files. It is painted, trimmed and seated
   from the car's own settings, and its doors, windows, frunk, liftgate or trunk, charge port, lights,
   mirrors, tires, seats and ride height show what the car last reported. Drag to turn it, tap a part for
   details. Read-only: nothing here talks to the car. */
import {
  ACESFilmicToneMapping, BoxGeometry, BufferGeometry, CanvasTexture, CatmullRomCurve3, CylinderGeometry,
  DirectionalLight, DoubleSide, ExtrudeGeometry, Float32BufferAttribute, Group, Mesh, MeshPhysicalMaterial,
  MeshStandardMaterial, MeshBasicMaterial, PerspectiveCamera, PlaneGeometry, PMREMGenerator, Raycaster, Scene,
  Shape, ShapeGeometry, ShapeUtils, SRGBColorSpace, TorusGeometry, TubeGeometry, Vector2, Vector3, WebGLRenderer,
  OrbitControls, RoomEnvironment, RoundedBoxGeometry,
} from './vendor/three-0.188.0.min.js';

/* ------------------------------------------------------------------ what the car's settings look like */
// Approximate colours: Lucid doesn't publish exact values, and screens differ.
const PAINT = {
  eureka_gold: ['Eureka Gold', '#b09869'], stellar_white: ['Stellar White', '#e6e8e7'], infinite_black: ['Infinite Black', '#121316'],
  cosmos_silver: ['Cosmos Silver', '#b4b8bb'], quantum_grey: ['Quantum Grey', '#5c6064'], zenith_red: ['Zenith Red', '#7c1520'],
  fathom_blue: ['Fathom Blue', '#22345a'], sapphire_blue: ['Sapphire Blue', '#1e3d8f'], lunar_titanium: ['Lunar Titanium', '#8c8880'],
  aurora_green: ['Aurora Green', '#31493d'], supernova_bronze: ['Supernova Bronze', '#7b5b3e'], gloss_black_primary: ['Gloss Black', '#0d0d0f'],
};
const TRIM = {   // name, colour, roughness, metalness
  platinum: ['Platinum (bright trim)', '#cfd2d6', 0.2, 1], stealth: ['Stealth (black trim)', '#0f1012', 0.25, 0.3],
  sapphire: ['Sapphire', '#14161b', 0.3, 0.5], surfrider: ['Surfrider', '#bcc0c4', 0.3, 0.9], base: ['Standard trim', '#1c1e22', 0.4, 0.3],
};
const INTERIOR = {
  santa_cruz: '#d3cec3', tahoe: '#2e3034', mojave: '#8b5d3e', mojave_purluxe: '#90694b', santa_monica: '#ccc3b2',
  big_basin: '#6e5d4d', yosemite: '#c6c6c1', ojai: '#d6ccbc', sapphire: '#20232f',
};
const RIMS = {   // spokes, spoke width, colour
  dream: [10, 0.03], dream_magnesium: [10, 0.03, '#3a3d42'], blade: [5, 0.075], blade_graphite: [5, 0.075, '#34373c'],
  lite: [5, 0.06], lite_stealth: [5, 0.06, '#26282c'], range: [0], range_stealth: [0, 0, '#26282c'], sport: [10, 0.028],
  sport_stealth: [10, 0.028, '#26282c'], sport_luster: [10, 0.028, '#dfe2e5'], sapphire_package: [7, 0.05, '#2a2d33'],
  aether: [0], orion: [5, 0.07], voyager: [7, 0.045],
};

// Proportions in metres. x runs front (+) to back (-), y is up, z runs left (-) to right (+).
const SPEC = {
  gravity: { W: 1.98, axF: 1.53, axR: -1.55, r: 0.385, arch: 0.47, bot: 0.24, nose: 2.44, tail: -2.44, hood: 0.82, yB: 1.03, yR: 1.62,
    A0: 1.0, A1: 0.08, D1: -1.94, D0: -2.2, wB: 1.84, wR: 1.56, B: -0.04, C: -1.1, rear: 'liftgate', rows: [0.28, -0.64, -1.52] },
  air: { W: 1.94, axF: 1.5, axR: -1.46, r: 0.36, arch: 0.44, bot: 0.2, nose: 2.42, tail: -2.42, hood: 0.7, yB: 0.88, yR: 1.38,
    A0: 0.98, A1: -0.04, D1: -0.92, D0: -1.7, wB: 1.8, wR: 1.4, B: -0.14, C: -1.24, rear: 'trunk', rows: [0.12, -0.88] },
};
const BT = 0.07, BS = 0.045;               // body edge rounding
const RIDE = { lowest: -0.045, low: -0.025, standard: 0, high: 0.03, highest: 0.055 };
const SIDES = { l: -1, r: 1 };
const DOOR_KEY = { fl: 'front left', fr: 'front right', rl: 'rear left', rr: 'rear right' };
const TIRE_WARN = { fl: 'left_front', fr: 'right_front', rl: 'left_rear', rr: 'right_rear' };
const ACCENT = '#5E9EFF', HEAT = '#ff7a1a', COOL = '#3fa2ff', AMBER = '#ffae1a';

/* ------------------------------------------------------------------ small geometry helpers */
const lerp = (a, b, t) => a + (b - a) * t;
function geo(positions) {
  const g = new BufferGeometry();
  g.setAttribute('position', new Float32BufferAttribute(positions, 3));
  g.computeVertexNormals();
  return g;
}
function roundedRect(x0, y0, x1, y1, r) {
  const s = new Shape();
  s.moveTo(x0 + r, y0); s.lineTo(x1 - r, y0); s.quadraticCurveTo(x1, y0, x1, y0 + r); s.lineTo(x1, y1 - r);
  s.quadraticCurveTo(x1, y1, x1 - r, y1); s.lineTo(x0 + r, y1); s.quadraticCurveTo(x0, y1, x0, y1 - r);
  s.lineTo(x0, y0 + r); s.quadraticCurveTo(x0, y0, x0 + r, y0);
  return s;
}
// Move each edge of a counter-clockwise convex polygon inward by f.
function inset(poly, f) {
  const n = poly.length, lines = [];
  for (let i = 0; i < n; i++) {
    const [ax, ay] = poly[i], [bx, by] = poly[(i + 1) % n], len = Math.hypot(bx - ax, by - ay);
    const nx = -(by - ay) / len, ny = (bx - ax) / len;
    lines.push([ax + nx * f, ay + ny * f, bx - ax, by - ay]);
  }
  return lines.map((l, i) => {
    const [px, py, dx, dy] = lines[(i + n - 1) % n], [qx, qy, ex, ey] = l;
    const t = ((qx - px) * ey - (qy - py) * ex) / (dx * ey - dy * ex);
    return [px + dx * t, py + dy * t];
  });
}
// Keep the part of a polygon between x = lo and x = hi.
function clipX(poly, lo, hi) {
  const cut = (pts, keep, x) => {
    const out = [];
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length], ia = keep(a[0]), ib = keep(b[0]);
      if (ia) out.push(a);
      if (ia !== ib) { const t = (x - a[0]) / (b[0] - a[0]); out.push([x, lerp(a[1], b[1], t)]); }
    }
    return out;
  };
  return cut(cut(poly, x => x >= lo, lo), x => x <= hi, hi);
}

/* ------------------------------------------------------------------ building the car */
function build(car, renderer) {
  const p = SPEC[car.model === 'air' ? 'air' : 'gravity'];
  const W = p.W, G = p.yB + BS, half = W / 2;
  const zh = y => lerp(p.wB / 2, p.wR / 2, (y - G) / (p.yR - G));    // greenhouse half width, narrowing upwards
  const root = new Group(), body = new Group(), wheels = new Group();
  root.add(body, wheels);
  const parts = {}, glows = [];
  const part = (id, obj) => { obj.traverse(o => { if (o.isMesh) o.userData.part = id; }); (parts[id] = parts[id] || []).push(obj); return obj; };

  // materials
  const paintHex = (PAINT[car.paint] || [null, '#8a8f96'])[1];
  const light = new Vector3(...hexRgb(paintHex)).length() > 1.2;
  const paint = () => new MeshPhysicalMaterial({ color: paintHex, metalness: light ? 0.25 : 0.4, roughness: 0.42, clearcoat: 0.35, clearcoatRoughness: 0.2, envMapIntensity: 0.55 });
  const trimDef = TRIM[car.look] || TRIM.base;
  const trim = new MeshStandardMaterial({ color: trimDef[1], roughness: trimDef[2], metalness: trimDef[3] });
  const gloss = new MeshPhysicalMaterial({ color: '#08090b', roughness: 0.15, metalness: 0.2, clearcoat: 1, side: DoubleSide });
  const glass = new MeshPhysicalMaterial({ color: '#06090d', roughness: 0.04, metalness: 0.25, transparent: true, opacity: 0.74, side: DoubleSide, depthWrite: false, envMapIntensity: 1.1 });
  const roofGlass = glass.clone(); roofGlass.opacity = 0.86; roofGlass.envMapIntensity = 0.6;
  const inside = new MeshStandardMaterial({ color: INTERIOR[car.interior] || '#3a3d42', roughness: 0.75 });
  const cabin = new MeshStandardMaterial({ color: '#15171a', roughness: 0.9 });
  const dark = new MeshStandardMaterial({ color: '#070809', roughness: 1 });
  const rubber = new MeshStandardMaterial({ color: '#141517', roughness: 0.92 });
  const mats = { glass, roofGlass };
  for (const m of [trim, gloss, glass, roofGlass, inside, cabin, dark, rubber]) m.userData.shared = true;

  // lower body: a side profile pushed out across the width, with the wheel arches cut in
  const s = new Shape(), b = p.bot;
  s.moveTo(p.tail + 0.14, b);
  for (const ax of [p.axR, p.axF]) {
    s.lineTo(ax - p.arch, b); s.lineTo(ax - p.arch, p.r);
    s.absarc(ax, p.r, p.arch, Math.PI, 0, true);
    s.lineTo(ax + p.arch, b);
  }
  s.lineTo(p.nose - 0.14, b);
  s.quadraticCurveTo(p.nose, b, p.nose + 0.01, b + 0.14);
  s.quadraticCurveTo(p.nose + 0.035, p.hood - 0.14, p.nose - 0.05, p.hood - 0.025);
  s.quadraticCurveTo(p.nose - 0.1, p.hood + 0.004, p.nose - 0.2, p.hood + 0.01);
  s.lineTo(p.A0, p.yB);
  s.lineTo(p.tail + 0.2, p.yB);
  s.quadraticCurveTo(p.tail - 0.01, p.yB, p.tail - 0.01, p.yB - 0.18);
  s.lineTo(p.tail - 0.02, b + 0.16);
  s.quadraticCurveTo(p.tail - 0.01, b, p.tail + 0.14, b);
  const depth = W - 2 * BT;
  const shell = new ExtrudeGeometry(s, { depth, bevelEnabled: true, bevelThickness: BT, bevelSize: BS, bevelSegments: 5, curveSegments: 20 });
  shell.translate(0, 0, -depth / 2);
  body.add(part('car', new Mesh(shell, paint())));
  // dark lower cladding and the underside
  const sill = new Mesh(new BoxGeometry(p.axF - p.axR - 2 * p.arch - 0.06, 0.09, W + 0.01), gloss);
  sill.position.set((p.axF + p.axR) / 2, b + 0.06, 0);
  body.add(part('car', sill));
  const under = new Mesh(new BoxGeometry(p.nose - p.tail - 0.3, 0.02, W - 0.1), dark);
  under.position.set((p.nose + p.tail) / 2, b + 0.005, 0);
  body.add(under);

  // the glass house: windscreen, roof, rear glass, and on each side a frame with window holes
  const gh = [[p.A0, G], [p.A1, p.yR], [p.D1, p.yR - 0.02], [p.D0, G]];
  const strip = (a, c, mat, id) => {
    const [x1, y1] = a, [x2, y2] = c;
    const m = new Mesh(geo([x1, y1, -zh(y1), x2, y2, -zh(y2), x2, y2, zh(y2), x1, y1, -zh(y1), x2, y2, zh(y2), x1, y1, zh(y1)]), mat);
    return part(id, m);
  };
  body.add(strip(gh[0], gh[1], glass, 'roof'));
  const roofMat = car.roof === 'metal' ? paint() : car.roof === 'carbon_fiber' ? gloss : roofGlass;
  mats.roof = roofMat;
  const roof = strip(gh[1], gh[2], roofMat, 'roof');
  body.add(roof);
  if (p.rear === 'trunk') body.add(strip(gh[2], gh[3], glass, 'roof'));
  const frameIn = inset(gh, 0.06);
  const winDefs = [['f', p.B + 0.055, 9], ['r', p.C + 0.05, p.B - 0.055], ['q', -9, p.C - 0.05]];
  const winPoly = {};
  for (const [k, lo, hi] of winDefs) winPoly[k] = clipX(frameIn, lo, hi);
  const to3 = (pts, side, off = 0) => pts.map(([x, y]) => [x, y, side * (zh(y) + off)]);
  const fan = pts => { const out = []; for (let i = 1; i < pts.length - 1; i++) out.push(...pts[0], ...pts[i], ...pts[i + 1]); return out; };
  for (const [sk, side] of Object.entries(SIDES)) {
    const contour = gh.map(([x, y]) => new Vector2(x, y));
    const holes = Object.values(winPoly).filter(w => w.length > 2).map(w => w.map(([x, y]) => new Vector2(x, y)).reverse());
    const all = [...contour, ...holes.flat()];
    const tris = ShapeUtils.triangulateShape(contour, holes);
    const pos = [];
    for (const t of tris) for (const i of t) pos.push(all[i].x, all[i].y, side * zh(all[i].y));
    body.add(part('car', new Mesh(geo(pos), gloss)));
    // bright or black strip along the bottom of the windows, and along the roof
    const belt = [[p.A0 - 0.03, G], [p.D0 + 0.02, G], [p.D0 + 0.02, G + 0.022], [p.A0 - 0.045, G + 0.022]];
    body.add(part('car', new Mesh(geo(fan(to3(belt, side, 0.004))), trim)));
    const rl = [[p.A1 - 0.02, p.yR - 0.012], [p.D1 + 0.02, p.yR - 0.03], [p.D1 + 0.02, p.yR - 0.045], [p.A1 - 0.03, p.yR - 0.027]];
    body.add(part('car', new Mesh(geo(fan(to3(rl, side, 0.004))), trim)));
    // the quarter window is fixed
    if (winPoly.q.length > 2) body.add(part('car', new Mesh(geo(fan(to3(winPoly.q, side, 0.002))), glass)));
  }

  // cabin: floor at window height, dashboard, seats, steering wheel
  const floor = new Mesh(new PlaneGeometry(p.A0 - p.D0 - 0.05, 2 * zh(G) - 0.03), cabin);
  floor.rotation.x = -Math.PI / 2; floor.position.set((p.A0 + p.D0) / 2, G + 0.003, 0);
  body.add(floor);
  const dash = new Mesh(new RoundedBoxGeometry(0.3, 0.12, 2 * zh(G) - 0.14, 2, 0.04), cabin);
  dash.position.set(p.A0 - 0.22, G + 0.06, 0);
  body.add(dash);
  const driver = car.drive_side === 'right' ? 1 : -1;
  const k = Math.min(1, Math.max(0.6, (p.yR - G) / 0.62));
  const seats = {};
  const seat = (x, z, w, key) => {
    const g = new Group(), m = inside.clone();
    const cush = new Mesh(new RoundedBoxGeometry(0.46, 0.1, w, 2, 0.035), m); cush.position.set(0, 0.05, 0);
    const back = new Mesh(new RoundedBoxGeometry(0.11, 0.32, w * 0.96, 2, 0.045), m); back.position.set(-0.2, 0.22, 0); back.rotation.z = 0.16;
    const head = new Mesh(new RoundedBoxGeometry(0.09, 0.11, w * 0.55, 2, 0.035), m); head.position.set(-0.235, 0.44, 0); head.rotation.z = 0.16;
    g.add(cush, back, head); g.position.set(x, G, z); g.scale.set(1, k, 1);
    seats[key] = m; glows.push(m);
    body.add(part('seat:' + key, g));
  };
  const front = driver < 0 ? ['driver', 'passenger'] : ['passenger', 'driver'];
  seat(p.rows[0], -0.42, 0.5, front[0]); seat(p.rows[0], 0.42, 0.5, front[1]);
  const layout = car.model === 'air' ? '5_seat' : (car.seats || '5_seat');
  if (layout === '6_seat') { seat(p.rows[1], -0.42, 0.5, 'rear left'); seat(p.rows[1], 0.42, 0.5, 'rear right'); }
  else { seat(p.rows[1], -0.5, 0.42, 'rear left'); seat(p.rows[1], 0, 0.42, 'rear center'); seat(p.rows[1], 0.5, 0.42, 'rear right'); }
  if (p.rows[2] !== undefined && layout !== '5_seat') { seat(p.rows[2], -0.38, 0.44, 'third left'); seat(p.rows[2], 0.38, 0.44, 'third right'); }
  const wheelMat = new MeshStandardMaterial({ color: '#1a1b1e', roughness: 0.6 });
  const steer = new Group(), ring = new Mesh(new TorusGeometry(0.15, 0.02, 10, 40), wheelMat);
  ring.rotation.y = Math.PI / 2; steer.add(ring);
  steer.position.set(p.rows[0] + 0.4, G + 0.2 * k, driver * 0.42); steer.rotation.z = 0.35;
  glows.push(wheelMat);
  body.add(part('wheel', steer));

  // doors: a panel on each side that swings open from its front edge, carrying its window
  const doors = {};
  const doorSpan = {
    f: [Math.min(p.A0 - 0.01, p.axF - p.arch - 0.04), p.B + 0.012],
    r: [p.B - 0.012, Math.max(p.C, p.axR + p.arch + 0.04)],
  };
  for (const [sk, side] of Object.entries(SIDES)) {
    for (const row of ['f', 'r']) {
      const id = row + sk, [xf, xr] = doorSpan[row], len = xf - xr, y0 = b + 0.1, y1 = G - 0.006;
      const g = new Group(); g.position.set(xf, 0, side * half);
      const panelGeo = new ExtrudeGeometry(roundedRect(-len, y0, -0.004, y1, 0.035), { depth: 0.012, bevelEnabled: false });
      if (side < 0) panelGeo.translate(0, 0, -0.012);
      const panel = new Mesh(panelGeo, paint());
      const handle = new Mesh(new BoxGeometry(0.15, 0.024, 0.012), trim);
      handle.position.set(-len + 0.24, y1 - 0.13, side * 0.016);
      const pane = new Mesh(geo(fan(to3(winPoly[row], side, 0.004).map(([x, y, z]) => [x - xf, y, z - side * half]))), glass);
      g.add(panel, handle, pane);
      const hole = new Mesh(new ShapeGeometry(roundedRect(xr, y0, xf, y1, 0.035)), dark);
      hole.position.z = side * (half + 0.0008); hole.visible = false;
      body.add(part('door:' + id, g), hole);
      doors[id] = { g, pane, hole, side, drop: (p.yR - G) * 0.95 };
    }
  }

  // frunk lid, hinged at the windscreen
  const F = [p.nose - 0.22, p.hood + 0.01 + BS], R = [p.A0, G];
  const hoodLen = Math.hypot(F[0] - R[0], F[1] - R[1]), hoodAng = Math.atan2(F[1] - R[1], F[0] - R[0]);
  const hood = new Group(); hood.position.set(R[0], R[1], 0); hood.rotation.z = hoodAng; hood.userData.base = hoodAng;
  const lid = new Mesh(new BoxGeometry(hoodLen - 0.04, 0.014, W - 0.32), paint()); lid.position.set(hoodLen / 2, 0.01, 0);
  hood.add(lid);
  const frunkHole = new Mesh(new BoxGeometry(hoodLen - 0.1, 0.004, W - 0.4), dark);
  frunkHole.position.set(R[0] + Math.cos(hoodAng) * hoodLen / 2, R[1] + Math.sin(hoodAng) * hoodLen / 2 + 0.004, 0);
  frunkHole.rotation.z = hoodAng; frunkHole.visible = false;
  body.add(part('frunk', hood), frunkHole);

  // liftgate (hinged at the roof) or trunk lid (hinged behind the rear glass)
  const rear = new Group(), rearHole = new Group();
  if (p.rear === 'liftgate') {
    const top = gh[2], bot = gh[3];
    rear.position.set(top[0], top[1], 0);
    const rel = ([x, y, z]) => [x - top[0], y - top[1], z];
    const g1 = [[top[0], top[1], -zh(top[1])], [bot[0], bot[1], -zh(bot[1])], [bot[0], bot[1], zh(bot[1])], [top[0], top[1], zh(top[1])]].map(rel);
    rear.add(new Mesh(geo([...g1[0], ...g1[1], ...g1[2], ...g1[0], ...g1[2], ...g1[3]]), glass));
    const x0 = p.tail - BS - 0.014;
    const low = new Shape();
    low.moveTo(bot[0] + 0.03, G + 0.004); low.lineTo(x0 + 0.2, G - 0.01); low.quadraticCurveTo(x0, G - 0.03, x0, G - 0.2);
    low.lineTo(x0, 0.6); low.lineTo(x0 + 0.03, 0.6); low.lineTo(x0 + 0.03, G - 0.2); low.quadraticCurveTo(x0 + 0.03, G - 0.05, x0 + 0.2, G - 0.04);
    low.lineTo(bot[0] + 0.05, G - 0.025);
    const lowGeo = new ExtrudeGeometry(low, { depth: W - 0.26, bevelEnabled: false });
    lowGeo.translate(-top[0], -top[1], -(W - 0.26) / 2);
    rear.add(new Mesh(lowGeo, paint()));
    const rh = new Mesh(new PlaneGeometry(W - 0.34, G - 0.64), dark);
    rh.rotation.y = -Math.PI / 2; rh.position.set(x0 + 0.02, (G + 0.64) / 2, 0);
    rearHole.add(rh);
  } else {
    const x0 = gh[3][0] + 0.01, x1 = p.tail + 0.12;
    rear.position.set(x0, G + 0.006, 0);
    const lidT = new Mesh(new BoxGeometry(x0 - x1, 0.014, W - 0.32), paint()); lidT.position.set(-(x0 - x1) / 2, 0, 0);
    rear.add(lidT);
    const rh = new Mesh(new BoxGeometry(x0 - x1 - 0.06, 0.004, W - 0.4), dark); rh.position.set((x0 + x1) / 2, G + 0.002, 0);
    rearHole.add(rh);
  }
  rearHole.visible = false;
  body.add(part('rear', rear), rearHole);

  // mirrors, folding backwards
  const mirrors = {};
  for (const [sk, side] of Object.entries(SIDES)) {
    const g = new Group(); g.position.set(p.A0 - 0.1, G + 0.04, side * (half - 0.02));
    const stalk = new Mesh(new BoxGeometry(0.06, 0.03, 0.12), gloss); stalk.position.set(0, 0, side * 0.06);
    const housing = new Mesh(new RoundedBoxGeometry(0.18, 0.11, 0.1, 2, 0.04), paint()); housing.position.set(-0.03, 0.02, side * 0.16);
    g.add(stalk, housing);
    body.add(part('mirrors', g));
    mirrors[sk] = g;
  }

  // lamps, placed on the body's surface
  const lamps = { head: [], tail: [] };
  body.updateMatrixWorld(true); rear.updateMatrixWorld(true);
  const surf = (y, z, dir, targets) => {
    const rc = new Raycaster(new Vector3(dir > 0 ? -4 : 4, y, z), new Vector3(dir, 0, 0));
    const h = rc.intersectObjects(targets, true)[0];
    return h ? h.point.x : (dir > 0 ? p.tail : p.nose);
  };
  for (const side of [-1, 1]) {
    const hy = p.hood - 0.1, ty = G - 0.11, hz = side * (half - 0.27), tz = side * (half - 0.25);
    const hm = new MeshStandardMaterial({ color: '#9aa1aa', roughness: 0.15, metalness: 0.85, emissive: '#000000' });
    const h = new Mesh(new RoundedBoxGeometry(0.05, 0.045, 0.38, 2, 0.02), hm); h.position.set(surf(hy, hz, -1, [body]) - 0.012, hy, hz);
    const tm = new MeshStandardMaterial({ color: '#4a0e12', roughness: 0.25, metalness: 0.2, emissive: '#000000' });
    const t = new Mesh(new RoundedBoxGeometry(0.05, 0.05, 0.4, 2, 0.02), tm); t.position.set(surf(ty, tz, 1, [body]) + 0.012, ty, tz);
    body.add(part('lights', h), part('lights', t));
    lamps.head.push(hm); lamps.tail.push(tm); glows.push(hm, tm);
  }

  // charge port on the left front fender, with a cable when plugged in
  const archTop = p.r + p.arch, size = Math.min(0.13, (G - archTop) * 0.7), px = p.axF - 0.12, py = (archTop + G) / 2;
  const port = new Group(); port.position.set(px + size / 2, py, -half - 0.001);
  const portGeo = new ExtrudeGeometry(roundedRect(-size, -size / 2, 0, size / 2, 0.02), { depth: 0.01, bevelEnabled: false });
  portGeo.translate(0, 0, -0.01);
  port.add(new Mesh(portGeo, paint()));
  const socket = new Mesh(new CylinderGeometry(size * 0.42, size * 0.42, 0.004, 28), dark);
  socket.rotation.x = Math.PI / 2; socket.position.set(px, py, -half - 0.0005);
  const ringMat = new MeshStandardMaterial({ color: '#202428', emissive: '#000000', roughness: 0.4 });
  const portRing = new Mesh(new TorusGeometry(size * 0.33, 0.007, 8, 32), ringMat);
  portRing.position.set(px, py, -half - 0.002);
  glows.push(ringMat);
  const curve = new CatmullRomCurve3([
    new Vector3(px, py, -half - 0.03), new Vector3(px - 0.08, py - 0.08, -half - 0.22),
    new Vector3(px - 0.18, 0.12, -half - 0.55), new Vector3(px - 0.24, 0.02, -half - 1.1), new Vector3(px - 0.3, 0.02, -half - 1.6),
  ]);
  const cable = new Mesh(new TubeGeometry(curve, 40, 0.018, 8, false), new MeshStandardMaterial({ color: '#1d1f22', roughness: 0.7 }));
  cable.material.userData.shared = true;
  const plug = new Mesh(new CylinderGeometry(0.035, 0.03, 0.09, 16), new MeshStandardMaterial({ color: '#2a2d31', roughness: 0.5 }));
  plug.rotation.x = Math.PI / 2; plug.position.set(px, py, -half - 0.05);
  cable.visible = plug.visible = false;
  body.add(part('port', port), part('port', socket), part('port', portRing), part('port', cable), part('port', plug));

  // wheels
  const tires = {};
  const [spokes, spokeW, rimHex] = RIMS[car.wheels] || [10, 0.03];
  const rimMat = new MeshStandardMaterial({ color: rimHex || '#b5b9be', metalness: 0.9, roughness: 0.28 });
  const faceMat = new MeshStandardMaterial({ color: spokes ? '#1c1e21' : (rimHex || '#b5b9be'), metalness: spokes ? 0.3 : 0.9, roughness: 0.35 });
  rimMat.userData.shared = faceMat.userData.shared = true;
  const rimR = p.r - 0.115;
  for (const [id, ax, side] of [['fl', p.axF, -1], ['fr', p.axF, 1], ['rl', p.axR, -1], ['rr', p.axR, 1]]) {
    const g = new Group(); g.position.set(ax, p.r, side * (half - 0.17));
    const tm = rubber.clone();
    const tire = new Mesh(new TorusGeometry(p.r - 0.105, 0.105, 18, 56), tm); tire.scale.z = 1.25;
    const barrel = new Mesh(new CylinderGeometry(rimR, rimR, 0.22, 40, 1, true), dark); barrel.rotation.x = Math.PI / 2;
    const face = new Mesh(new CylinderGeometry(rimR, rimR, 0.02, 48), faceMat); face.rotation.x = Math.PI / 2; face.position.z = side * 0.11;
    const lip = new Mesh(new TorusGeometry(rimR, 0.012, 8, 48), rimMat); lip.position.z = side * 0.115;
    g.add(tire, barrel, face, lip);
    if (spokes) {
      for (let i = 0; i < spokes; i++) {
        const a = (i / spokes) * Math.PI * 2, sp = new Mesh(new BoxGeometry(spokeW, rimR * 0.86, 0.02), rimMat);
        sp.position.set(Math.cos(a) * rimR * 0.5, Math.sin(a) * rimR * 0.5, side * 0.125); sp.rotation.z = a - Math.PI / 2;
        g.add(sp);
      }
    } else {
      for (let i = 0; i < 6; i++) {
        const a = (i / 6) * Math.PI * 2, sl = new Mesh(new BoxGeometry(0.05, 0.03, 0.02), dark);
        sl.position.set(Math.cos(a) * rimR * 0.72, Math.sin(a) * rimR * 0.72, side * 0.124); sl.rotation.z = a;
        g.add(sl);
      }
    }
    const capM = new Mesh(new CylinderGeometry(0.045, 0.045, 0.03, 20), rimMat); capM.rotation.x = Math.PI / 2; capM.position.z = side * 0.13;
    g.add(capM);
    wheels.add(part('tire:' + id, g));
    tires[id] = tm; glows.push(tm);
  }

  // soft shadow on the ground
  const c = document.createElement('canvas'); c.width = c.height = 128;
  const x = c.getContext('2d'), grad = x.createRadialGradient(64, 64, 4, 64, 64, 64);
  grad.addColorStop(0, 'rgba(0,0,0,0.75)'); grad.addColorStop(0.55, 'rgba(0,0,0,0.35)'); grad.addColorStop(1, 'rgba(0,0,0,0)');
  x.fillStyle = grad; x.fillRect(0, 0, 128, 128);
  const shadowTex = new CanvasTexture(c);
  const shadow = new Mesh(new PlaneGeometry(p.nose - p.tail + 1.4, W + 1.6), new MeshBasicMaterial({ map: shadowTex, transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; shadow.position.y = 0.002;
  root.add(shadow);

  return { root, body, parts, doors, hood, frunkHole, rear, rearHole, mirrors, lamps, seats, wheelMat, ringMat, cable, plug, port, tires, glows, mats, spec: p };
}

function hexRgb(h) { const n = parseInt(h.slice(1), 16); return [(n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255]; }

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
  car: [[5.5, 2.3, -5.7], [0, 0.72, 0]],
  left: [[0.1, 1.6, -7.6], [-0.15, 0.8, 0]],
  right: [[0.1, 1.6, 7.6], [-0.15, 0.8, 0]],
  top: [[-0.3, 7.6, -1.3], [-0.3, 0.9, 0]],
  port: [[4.0, 1.6, -4.1], [1.2, 0.8, -0.9]],
  front: [[6.8, 2.6, -2.1], [0.9, 0.8, 0]],
  rear: [[-6.4, 2.6, -3.0], [-1.4, 0.9, 0]],
  tireF: [[4.6, 1.0, -4.6], [1.5, 0.45, -0.9]],
  tireR: [[-4.4, 1.0, -4.6], [-1.5, 0.45, -0.9]],
};
const VIEW_FOR = { car: 'car', doors: 'left', tires: 'tireF', seats: 'top', port: 'port', frunk: 'front', lights: 'front', rear: 'rear', mirrors: 'front' };

export function mount(el, s, car, fmt) {
  const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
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
    renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'low-power' });
  } catch (e) {
    stage.innerHTML = '<p class="muted" style="padding:20px">This browser can\'t show the 3D car (WebGL is turned off or not supported).</p>';
    return { update() {}, dispose() {} };
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.toneMapping = ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  const scene = new Scene();
  const pmrem = new PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  const envTex = pmrem.fromScene(room, 0.04).texture;
  if (room.dispose) room.dispose();
  scene.environment = envTex;
  const sun = new DirectionalLight('#ffffff', 1.4); sun.position.set(4, 8, -3); scene.add(sun);
  const camera = new PerspectiveCamera(30, 1, 0.1, 60);
  const controls = new OrbitControls(camera, canvas);
  Object.assign(controls, { enableDamping: true, dampingFactor: 0.09, enablePan: false, enableZoom: false, rotateSpeed: 0.75, minPolarAngle: 0.05, maxPolarAngle: 1.5 });
  canvas.style.touchAction = 'pan-y';   // on phones a vertical swipe still scrolls the page

  let car3 = null, key = '', state = s, config = car || {}, selected = 'car', hovered = null, xray = false;
  const anim = {};            // id -> { v, t }
  let raf = 0, last = 0, tween = null, visible = true;

  const carKey = c => [c.model, c.paint, c.look, c.wheels, c.interior, c.roof, c.seats, c.drive_side].join('|');

  function rebuild() {
    if (car3) { scene.remove(car3.root); disposeTree(car3.root); }
    car3 = build(config, renderer);
    scene.add(car3.root);
    key = carKey(config);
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

  // how far each moving part is open, 0..1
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
      d.g.rotation.y = d.side * 0.95 * o;
      d.pane.position.y = -anim['win:' + id].v * d.drop;
      d.hole.visible = o > 0.02;
    }
    c.hood.rotation.z = c.hood.userData.base + anim.hood.v * 0.6;
    c.frunkHole.visible = anim.hood.v > 0.02;
    c.rear.rotation.z = -anim.rear.v * (c.spec.rear === 'liftgate' ? 1.25 : 0.9);
    c.rearHole.visible = anim.rear.v > 0.02;
    c.port.rotation.y = -anim.port.v * 1.75;
    c.mirrors.l.rotation.y = anim['mirror:l'].v * 1.15;
    c.mirrors.r.rotation.y = -anim['mirror:r'].v * 1.15;
    c.body.position.y = anim.ride.v;
    return moving;
  }

  function glowAll(time) {
    const c = car3, st = state || {};
    const blink = (st.lights_on || []).includes('hazard lights') && Math.floor(time / 450) % 2 === 0;
    const heads = (st.lights_on || []).includes('headlights');
    c.lamps.head.forEach(m => setGlow(m, blink ? AMBER : '#ffffff', blink ? 2.6 : heads ? 2.4 : 0));
    c.lamps.tail.forEach(m => setGlow(m, blink ? AMBER : '#ff2424', blink ? 2.6 : heads ? 1.8 : 0));
    const seats = st.seats || {};
    for (const [key, m] of Object.entries(c.seats)) {
      const lv = seatLevel(seats[key]), lvl = { low: 0.32, medium: 0.58, high: 0.9 };
      if (lv.heat) setGlow(m, HEAT, lvl[lv.heat] || 0.5);
      else if (lv.cool) setGlow(m, COOL, lvl[lv.cool] || 0.5);
      else setGlow(m, '#000000', 0);
    }
    const wh = { '1': 0.35, '2': 0.6, '3': 0.9 }[String(st.wheel_heat || '').replace('level_', '')];
    setGlow(c.wheelMat, HEAT, wh || 0);
    const charging = st.charge_state === 'charging', plugged = st.charge_state && !['not_connected', 'unknown'].includes(st.charge_state);
    setGlow(c.ringMat, charging ? '#5CC99A' : ACCENT, charging ? 1.2 + Math.sin(time / 380) * 0.8 : plugged ? 1.2 : 0);
    c.cable.visible = c.plug.visible = !!plugged;
    const warn = st.tire_warn || [], broken = st.tire_sensor || [];
    for (const [id, m] of Object.entries(c.tires)) setGlow(m, AMBER, warn.includes(TIRE_WARN[id]) || broken.includes(TIRE_WARN[id]) ? 0.5 : 0);
    // highlight what is hovered or selected, on top of any state glow
    const mark = new Set([hovered, selected].filter(Boolean));
    for (const [id, list] of Object.entries(c.parts)) {
      const on = mark.has(id) || [...mark].some(m => (m === 'doors' && id.startsWith('door:')) || (m === 'tires' && id.startsWith('tire:')) || (m === 'seats' && id.startsWith('seat:')));
      if (id === 'car' || id === 'roof') continue;
      for (const obj of list) obj.traverse(o => {
        if (!o.isMesh || !o.material || o.material.userData.shared || !o.material.emissive) return;
        const mm = o.material;
        if (on && (mm.userData.glow || 0) < 0.05) { mm.emissive.set(ACCENT); mm.emissiveIntensity = 0.2; }
        else if (!on && (mm.userData.glow || 0) < 0.05) { mm.emissive.set('#000000'); mm.emissiveIntensity = 0; }
      });
    }
    const see = xray || ['seats', 'wheel', 'roof'].includes(selected) || String(selected).startsWith('seat:');
    const rm = c.mats.roof, glassRoof = rm === c.mats.roofGlass, want = see || glassRoof;
    if (rm.transparent !== want) { rm.transparent = want; rm.needsUpdate = true; }
    rm.opacity = see ? 0.1 : glassRoof ? 0.86 : 1;
    rm.depthWrite = !want;
    c.mats.glass.opacity = see ? 0.16 : 0.74;
    return (st.lights_on || []).includes('hazard lights') || charging;
  }

  function setGlow(m, color, intensity) {
    m.userData.glow = intensity; m.emissive.set(color); m.emissiveIntensity = intensity;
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
    if ((busy || live) && visible) { raf = requestAnimationFrame(frame); } else last = 0;
  }
  const kick = () => { if (!raf) raf = requestAnimationFrame(frame); };

  function fit() {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = w / h < 1.25 ? 34 : 28;
    // on wide screens the details panel covers the right side: centre the car in what is left
    const panel = getComputedStyle(info).position === 'absolute' ? info.offsetWidth + 24 : 0;
    if (panel && w > panel * 2) camera.setViewOffset(w, h, panel / 2, 0, w, h); else camera.clearViewOffset();
    camera.updateProjectionMatrix();
    kick();
  }

  function goTo(view, instant) {
    const [pos, tgt] = VIEWS[view] || VIEWS.car, sc = (car3 && car3.spec === SPEC.air ? 0.95 : 1) * 1.12;
    const p1 = new Vector3(...pos), t1 = new Vector3(...tgt);
    p1.sub(t1).multiplyScalar(sc).add(t1);
    if (camera.aspect < 1.25 && ['car', 'front', 'rear', 'left', 'right'].includes(view)) p1.sub(t1).multiplyScalar(1.08).add(t1);
    if (instant || reduce) { camera.position.copy(p1); controls.target.copy(t1); controls.update(); kick(); return; }
    tween = { start: performance.now(), ms: 750, p0: camera.position.clone(), t0: controls.target.clone(), p1, t1 };
    kick();
  }

  function select(id, moveCamera = true) {
    selected = id;
    partsBar.querySelectorAll('button').forEach(b => {
      const group = b.dataset.part;
      b.setAttribute('aria-pressed', String(group === id || (group === 'doors' && id.startsWith('door:')) || (group === 'tires' && id.startsWith('tire:')) || (group === 'seats' && (id.startsWith('seat:') || id === 'wheel'))));
    });
    info.innerHTML = describe(id, state || {}, config, car3.spec, fmt);
    if (moveCamera) goTo(VIEW_FOR[id] || 'car');
    kick();
  }

  // picking: a tap (not a drag) selects the part under the finger or pointer
  const ray = new Raycaster(), ptr = new Vector2();
  let down = null;
  function hit(ev) {
    const r = canvas.getBoundingClientRect();
    ptr.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ptr, camera);
    for (const h of ray.intersectObject(car3.root, true)) {
      let o = h.object, shown = true;
      for (let q = o; q; q = q.parent) if (!q.visible) shown = false;
      if (shown && o.userData.part) return o.userData.part;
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
      if (carKey(config) !== key) rebuild();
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
      if (car3) disposeTree(car3.root);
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
    for (const m of ms) if (!seen.has(m)) { seen.add(m); if (m.map) m.map.dispose(); m.dispose(); }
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
    return panel('Charge port', rows);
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
  ], 'A stylised model: colours are close, not exact. Tap a part, or use the buttons below.');
}
