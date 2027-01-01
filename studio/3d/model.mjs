// The shape of the Creta-size cabin, in metres. +z is the front of the car,
// +y is up and +x is the car's left, so the driver sits at negative x (India).
// build.mjs adds the daylight and writes the file the website loads.
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";

const clamp = (n, a = 0, b = 1) => Math.max(a, Math.min(b, n));
const step = (a, b, n) => { const t = clamp((n - a) / (b - a)); return t * t * (3 - 2 * t); };
const V = (x, y, z) => new THREE.Vector3(x, y, z);
// Value of a line given as [[position, value], ...], eased between points.
function along(line, at) {
  if (at <= line[0][0]) return line[0][1];
  for (let i = 1; i < line.length; i++) {
    const [a, from] = line[i - 1], [b, to] = line[i];
    if (at <= b) return from + (to - from) * step(a, b, at);
  }
  return line.at(-1)[1];
}
const range = (a, b, n) => Array.from({ length: n + 1 }, (_, i) => a + ((b - a) * i) / n);

export const parts = []; // { name, material, group, geometry }
let group = "cabin";
function add(material, geometry, matrix) {
  if (matrix) geometry.applyMatrix4(matrix);
  if (!geometry.index) geometry = mergeVertices(geometry);
  if (!geometry.attributes.edge) geometry.setAttribute("edge", new THREE.BufferAttribute(new Float32Array(geometry.attributes.position.count).fill(1), 1));
  if (!geometry.attributes.uv) geometry.setAttribute("uv", new THREE.BufferAttribute(new Float32Array(geometry.attributes.position.count * 2), 2));
  parts.push({ material, group, geometry });
  return geometry;
}
const at = (x, y, z, rx = 0, ry = 0, rz = 0) => new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(rx, ry, rz)).setPosition(x, y, z);
const box = (w, h, d, r = 0.01, seg = 3) => new RoundedBoxGeometry(w, h, d, seg, Math.min(r, w / 2.01, h / 2.01, d / 2.01));
const tube = (points, r, seg = 40, round = 8, closed = false) => new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points, closed), seg, r, round, closed);

// A surface from a grid of points. uv is in metres so patterns keep their size.
function grid(rows, cols, point, { flip = false, edge, uv } = {}) {
  const pos = [], uvs = [], edges = [], index = [];
  for (const r of rows) for (const c of cols) {
    const p = point(r, c);
    pos.push(p.x, p.y, p.z);
    uvs.push(...(uv ? uv(r, c, p) : [c, r]));
    edges.push(edge ? edge(r, c) : 1);
  }
  const n = cols.length;
  for (let i = 0; i < rows.length - 1; i++) for (let j = 0; j < n - 1; j++) {
    const a = i * n + j, b = a + 1, c = a + n, d = c + 1;
    flip ? index.push(a, c, b, b, c, d) : index.push(a, b, c, b, d, c);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  g.setAttribute("edge", new THREE.Float32BufferAttribute(edges, 1));
  g.setIndex(index);
  g.computeVertexNormals();
  return g;
}

// ---------------------------------------------------------------- stitching
const stitch = { pos: [], nor: [], index: [] };
function sew(points, normals, pitch = 0.0078) {
  const length = [0];
  for (let i = 1; i < points.length; i++) length.push(length[i - 1] + points[i].distanceTo(points[i - 1]));
  const total = length.at(-1), sample = (s) => {
    let i = 1;
    while (i < points.length - 1 && length[i] < s) i++;
    const t = (s - length[i - 1]) / (length[i] - length[i - 1] || 1);
    return [points[i - 1].clone().lerp(points[i], t), normals[i - 1].clone().lerp(normals[i], t).normalize()];
  };
  for (let s = pitch / 2; s < total - pitch / 2; s += pitch) {
    const [p, n] = sample(s), [q] = sample(s + 0.001);
    const along_ = q.sub(p).normalize(), side = new THREE.Vector3().crossVectors(n, along_).normalize();
    // Each thread is a small rounded bar that dips into the leather at its ends.
    const first = stitch.pos.length / 3, half = pitch * 0.34, w = 0.00085;
    for (const [l, h, k] of [[-1, -0.0006, 0.5], [-0.5, 0.0009, 1], [0.5, 0.0009, 1], [1, -0.0006, 0.5]]) {
      for (const [a, up] of [[-1, 0], [0, 1], [1, 0]]) {
        const v = p.clone().addScaledVector(along_, l * half).addScaledVector(side, a * w * k).addScaledVector(n, h + up * w * 0.9);
        const m = side.clone().multiplyScalar(a).addScaledVector(n, up + 0.5).addScaledVector(along_, l * 0.3).normalize();
        stitch.pos.push(v.x, v.y, v.z);
        stitch.nor.push(m.x, m.y, m.z);
      }
    }
    for (let r = 0; r < 3; r++) for (let c = 0; c < 2; c++) {
      const a = first + r * 3 + c;
      stitch.index.push(a, a + 1, a + 3, a + 1, a + 4, a + 3);
    }
  }
}

// --------------------------------------------------------------- upholstery
// A padded panel that follows a spine. Across it: a centre insert, a seam, a
// raised bolster, then the side and back. shape gives widths along its length.
function pad({ spine, up, x0 = 0, shape, inset, rows = 70, round = 0.05, insert = "seatInsert", side = "seatSide", sewn = true, fine = 9, back = true }) {
  const curve = new THREE.CatmullRomCurve3(spine.map(([z, y]) => V(0, y, z)), false, "centripetal");
  const L = curve.getLength(), [t0, t1] = inset || [2, 2];
  const halfAt = (t) => {
    const { w, ins, c = 0.03, b = 0.04, D = 0.09 } = shape(t);
    return new THREE.CatmullRomCurve3([
      V(0, c, 0), V(ins * 0.6, c + 0.001, 0), V(ins, c + 0.003, 0), V(ins + (w - ins) * 0.5, c + b, 0),
      V(w * 0.965, c + b * 0.45, 0), V(w, c * 0.2 - D * 0.35, 0), V(w * 0.95, -D * 0.9, 0), V(w * 0.6, -D, 0), V(0, -D, 0),
    ], false, "centripetal");
  };
  const cache = new Map();
  const place = (k, t) => {
    if (!cache.has(t)) cache.set(t, [halfAt(t), curve.getPointAt(clamp(t)), curve.getTangentAt(clamp(t)), shape(t)]);
    const [half, base, tan, s] = cache.get(t), p = half.getPoint(Math.abs(k) / 8);
    const sx = Math.sign(k), c = s.c ?? 0.03, D = s.D ?? 0.09;
    let x = p.x, z = p.y;
    if (inset) { // pull the seams in, and puff the insert slightly between them
      const inRow = t > t0 - 0.02 && t < t1 + 0.02, dx = Math.abs(x - s.ins), dt = Math.min(Math.abs(t - t0), Math.abs(t - t1)) * L;
      const top = Math.abs(k) < 4 ? 1 : 0;
      const groove = Math.max(inRow ? Math.exp(-((dx / 0.006) ** 2)) : 0, x < s.ins ? Math.exp(-((dt / 0.006) ** 2)) : 0);
      z -= 0.0075 * groove * top;
      if (x < s.ins && t > t0 && t < t1) z += 0.007 * step(0, 0.05, Math.min(s.ins - x, dt));
    }
    // Close the two ends like a pillow.
    const q = Math.max(1 - (t * L) / round, 1 - ((1 - t) * L) / round, 0), shut = Math.sqrt(Math.max(0, 1 - q * q)), mid = (c - D) / 2;
    z = mid + (z - mid) * shut;
    x *= 1 - (0.035 / s.w) * (1 - shut);
    const n = up ? V(0, -tan.z, tan.y) : V(0, tan.z, -tan.y);
    return V(x0 + x * sx, base.y + n.y * z, base.z + n.z * z);
  };
  const near = [0.03, 0.07, 0.13, 0.22, 0.34], half = [
    ...range(0, 2, fine * 2).filter((k) => k < 1.6), ...near.map((d) => 2 - d).reverse(), 2, ...near.map((d) => 2 + d),
    ...range(2.5, 4, 8), ...range(4.25, 8, back ? 12 : 8)];
  const cols = [...half.slice(1).map((k) => -k).reverse(), ...half];
  const ends = [0, 0.006, 0.02, 0.05, 0.1, 0.18, 0.3, 0.45, 0.65, 0.85].map((n) => (n * round) / L);
  const extra = inset ? [t0, t1].flatMap((t) => [-0.012, -0.007, -0.0035, 0, 0.0035, 0.007, 0.012].map((d) => t + d / L)) : [];
  const rowsAt = [...new Set([...ends, ...ends.map((n) => 1 - n), ...extra, ...range(round / L, 1 - round / L, rows).filter((t) => extra.every((e) => Math.abs(e - t) > 0.003))])].sort((a, b) => a - b);

  const whole = grid(rowsAt, cols, (t, k) => place(k, t));
  const pos = whole.attributes.position, n = cols.length;
  // Right way out: the middle of the front must face away from the spine.
  const centre = half.length - 1, r = Math.floor(rowsAt.length / 2), front = V().fromBufferAttribute(pos, r * n + centre), rear = V().fromBufferAttribute(pos, r * n);
  const nor = whole.attributes.normal, facing = V().fromBufferAttribute(nor, r * n + centre).dot(front.clone().sub(rear));
  if (facing < 0) { const ix = whole.index.array; for (let i = 0; i < ix.length; i += 3) [ix[i], ix[i + 1]] = [ix[i + 1], ix[i]]; whole.computeVertexNormals(); }
  // Where the two halves meet at the back, share the light.
  for (let i = 0; i < rowsAt.length; i++) {
    const a = i * n, b = a + n - 1, m = V().fromBufferAttribute(nor, a).add(V().fromBufferAttribute(nor, b)).normalize();
    nor.setXYZ(a, m.x, m.y, m.z); nor.setXYZ(b, m.x, m.y, m.z);
  }
  // Distance across the leather, from the middle, for patterns and grain.
  const uv = whole.attributes.uv, edge = whole.attributes.edge, p = V(), q = V();
  for (let i = 0; i < rowsAt.length; i++) {
    uv.setXY(i * n + centre, 0, rowsAt[i] * L);
    for (const dir of [-1, 1]) for (let j = centre + dir, s = 0; j >= 0 && j < n; j += dir) {
      s += p.fromBufferAttribute(pos, i * n + j).distanceTo(q.fromBufferAttribute(pos, i * n + j - dir));
      uv.setXY(i * n + j, s * dir, rowsAt[i] * L);
    }
    const s = shape(rowsAt[i]);
    for (let j = 0; j < n; j++) {
      const x = Math.abs(pos.getX(i * n + j) - x0), dt = Math.min(rowsAt[i] - t0, t1 - rowsAt[i]) * L;
      edge.setX(i * n + j, inset ? step(0.001, 0.016, Math.min(s.ins - x, dt)) : 1);
    }
  }
  const inside = [], outside = [], ix = whole.index.array;
  for (let i = 0; i < ix.length; i += 3) {
    const tri = [ix[i], ix[i + 1], ix[i + 2]];
    const isIn = inset && tri.every((v) => Math.abs(cols[v % n]) <= 2 + 1e-6 && rowsAt[Math.floor(v / n)] >= t0 - 1e-6 && rowsAt[Math.floor(v / n)] <= t1 + 1e-6);
    (isIn ? inside : outside).push(...tri);
  }
  const pick = (index) => {
    const map = new Map(), out = new THREE.BufferGeometry(), list = [];
    const idx = index.map((v) => { if (!map.has(v)) { map.set(v, list.length); list.push(v); } return map.get(v); });
    for (const [name, size] of [["position", 3], ["normal", 3], ["uv", 2], ["edge", 1]]) {
      const src = whole.attributes[name], arr = new Float32Array(list.length * size);
      list.forEach((v, i) => { for (let c = 0; c < size; c++) arr[i * size + c] = src.array[v * size + c]; });
      out.setAttribute(name, new THREE.BufferAttribute(arr, size));
    }
    return out.setIndex(idx);
  };
  if (inside.length) add(insert, pick(inside));
  add(side, pick(outside));

  if (inset && sewn) {
    const normal = (k, t) => {
      const a = place(k, t), b = place(k + 0.02, t), c = place(k, Math.min(1, t + 0.004));
      const m = b.sub(a).cross(c.sub(a)).normalize(), g = curve.getTangentAt(clamp(t)), out = up ? V(0, -g.z, g.y) : V(0, g.z, -g.y);
      return m.dot(out) < 0 ? m.negate() : m;
    };
    const line = (list) => sew(list.map(([k, t]) => place(k, t)), list.map(([k, t]) => normal(k, t)));
    const offset = (t, d) => { // how far past the seam the needle runs
      let k = 2, last = place(2, t), s = 0;
      while (s < d && k < 3.4) { k += 0.02; const next = place(k, t); s += next.distanceTo(last); last = next; }
      return k;
    };
    for (const d of [0.0075, 0.0135]) {
      for (const s of [-1, 1]) line(range(t0 - d / L, t1 + d / L, 60).map((t) => [s * offset(t, d), t]));
      for (const t of [t0 - d / L, t1 + d / L]) line(range(-2.15, 2.15, 40).map((k) => [k, t]));
    }
    for (const s of [-1, 1]) line(range(0.1, 0.93, 60).map((t) => [s * 4.1, t]));
  }
  return { place, L };
}

function headrest(x, y, z, lean, w = 0.132, h = 0.165, d = 0.058) {
  const s = Math.sin(lean), c = Math.cos(lean);
  pad({ x0: x, up: true, spine: [[z, y], [z - s * h * 0.5 + 0.006, y + c * h * 0.5], [z - s * h, y + c * h]], rows: 20, round: 0.062, fine: 5,
    shape: (t) => ({ w: w * along([[0, 0.86], [0.4, 1], [0.75, 0.97], [1, 0.8]], t), ins: w * 0.62, c: d * 0.8, b: 0.004, D: d * 0.9 }), inset: [0.17, 0.85], insert: "seatSide" });
  for (const side of [-1, 1]) add("chrome", tube([V(x + side * 0.055, y - 0.075, z + s * 0.075), V(x + side * 0.055, y + 0.05, z - s * 0.05)], 0.0058, 4, 12));
}

function frontSeat(x) {
  const inner = x < 0 ? 1 : -1; // towards the middle of the car
  // Cushion, from the back to the front edge.
  pad({ x0: x, spine: [[-0.27, 0.312], [-0.12, 0.298], [0.05, 0.322], [0.19, 0.342], [0.262, 0.325], [0.292, 0.268]], rows: 64, round: 0.055, inset: [0.1, 0.8],
    shape: (t) => ({ w: along([[0, 0.235], [0.3, 0.262], [0.85, 0.258], [1, 0.235]], t), ins: along([[0, 0.148], [1, 0.166]], t), c: 0.035, b: along([[0, 0.02], [0.35, 0.046], [0.75, 0.036], [1, 0.006]], t), D: 0.085 }) });
  // Backrest, with lumbar curve and shoulder bolsters.
  pad({ x0: x, up: true, spine: [[-0.215, 0.3], [-0.232, 0.42], [-0.277, 0.58], [-0.345, 0.76], [-0.41, 0.915], [-0.428, 0.955]], rows: 76, round: 0.05, inset: [0.13, 0.83],
    shape: (t) => ({ w: along([[0, 0.222], [0.35, 0.262], [0.68, 0.252], [0.86, 0.205], [1, 0.158]], t), ins: along([[0, 0.145], [0.5, 0.158], [1, 0.142]], t),
      c: 0.045, b: along([[0, 0.02], [0.3, 0.056], [0.62, 0.05], [0.86, 0.014], [1, 0.002]], t), D: along([[0, 0.075], [0.5, 0.078], [1, 0.05]], t) }) });
  headrest(x, 0.992, -0.446, 0.16);
  // Base, rails, and the plastic trim on the door side with its levers.
  add("plastic", box(0.46, 0.1, 0.46, 0.035), at(x, 0.215, 0));
  for (const s of [-1, 1]) add("metal", box(0.035, 0.03, 0.56, 0.006), at(x + s * 0.19, 0.118, 0.0));
  for (const s of [-1, 1]) add("plastic", box(0.032, 0.09, 0.44, 0.015), at(x + s * 0.252, 0.245, -0.02, 0.05));
  add("plasticGloss", box(0.018, 0.022, 0.14, 0.008), at(x - inner * 0.272, 0.262, 0.05, 0.05));
  // Belt buckle beside the console.
  add("plastic", box(0.026, 0.1, 0.05, 0.008), at(x + inner * 0.262, 0.36, -0.19, -0.25, 0, inner * 0.06));
  add("red", box(0.018, 0.008, 0.032, 0.003), at(x + inner * 0.265, 0.411, -0.203, -0.25, 0, inner * 0.06));
}
frontSeat(-0.365);
frontSeat(0.365);

// Rear bench: two outer places and a narrow middle one.
for (const [x, w, ins] of [[-0.4, 0.262, 0.168], [0.4, 0.262, 0.168], [0, 0.136, 0.095]]) {
  const middle = x === 0, b = middle ? 0.01 : 0.03;
  pad({ x0: x, spine: [[-1.3, 0.335], [-1.1, 0.33], [-0.9, 0.352], [-0.79, 0.346], [-0.752, 0.28]], rows: 46, round: 0.05, inset: [0.14, 0.82], fine: middle ? 6 : 9,
    shape: () => ({ w, ins, c: middle ? 0.042 : 0.036, b, D: 0.09 }) });
  pad({ x0: x, up: true, spine: [[-1.215, 0.34], [-1.262, 0.5], [-1.345, 0.72], [-1.42, 0.9], [-1.432, 0.93]], rows: 56, round: 0.045, inset: [0.14, 0.86], fine: middle ? 6 : 9,
    shape: (t) => ({ w: w * along([[0, 1], [0.8, 1], [1, 0.965]], t), ins, c: middle ? 0.046 : 0.04, b: b * along([[0, 0.6], [0.5, 1], [0.85, 0.5], [1, 0.1]], t), D: 0.06 }) });
  headrest(x, middle ? 0.945 : 0.965, middle ? -1.44 : -1.443, 0.2, middle ? 0.105 : 0.125, middle ? 0.1 : 0.14, 0.05);
}
add("plastic", box(1.3, 0.16, 0.44, 0.04), at(0, 0.19, -1.04));

const sg = new THREE.BufferGeometry();
sg.setAttribute("position", new THREE.Float32BufferAttribute(stitch.pos, 3));
sg.setAttribute("normal", new THREE.Float32BufferAttribute(stitch.nor, 3));
sg.setIndex(stitch.index);

// --------------------------------------------------------------- body shell
const wallX = (y, z) => (y < 0.8 ? 0.742 - 0.14 * (y - 0.52) ** 2 : 0.731 - (y - 0.8) * 0.4 - 0.1 * (y - 0.8) ** 2) - 0.035 * step(0.45, 1.1, z) - 0.05 * step(-1.2, -2, z);

// Rounds the corners of an outline.
function rounded(points, r) {
  const out = [], n = points.length;
  points.forEach((p, i) => {
    const a = new THREE.Vector2(...points[(i + n - 1) % n]), b = new THREE.Vector2(...p), c = new THREE.Vector2(...points[(i + 1) % n]);
    const u = a.clone().sub(b), v = c.clone().sub(b), m = Math.min(r, u.length() * 0.45, v.length() * 0.45);
    const s = b.clone().addScaledVector(u.normalize(), m), e = b.clone().addScaledVector(v.normalize(), m);
    for (let t = 0; t <= 6; t++) { const k = t / 6; out.push(new THREE.Vector2((1 - k) ** 2 * s.x + 2 * k * (1 - k) * b.x + k * k * e.x, (1 - k) ** 2 * s.y + 2 * k * (1 - k) * b.y + k * k * e.y)); }
  });
  return out;
}
// Fills an outline with holes, splits it into small triangles and bends it.
function sheet(outline, holes, bend, max = 0.045) {
  let tris = THREE.ShapeUtils.triangulateShape(outline, holes);
  const pts = [outline, ...holes].flat().map((p) => p.clone());
  for (let pass = 0; pass < 9; pass++) {
    const mids = new Map(), next = [];
    const mid = (a, b) => {
      if (pts[a].distanceTo(pts[b]) <= max) return -1;
      const key = a < b ? `${a}_${b}` : `${b}_${a}`;
      if (!mids.has(key)) { mids.set(key, pts.length); pts.push(pts[a].clone().lerp(pts[b], 0.5)); }
      return mids.get(key);
    };
    for (const [a, b, c] of tris) {
      const ab = mid(a, b), bc = mid(b, c), ca = mid(c, a), cut = (ab >= 0) + (bc >= 0) + (ca >= 0);
      if (!cut) next.push([a, b, c]);
      else if (cut === 3) next.push([a, ab, ca], [ab, b, bc], [ca, bc, c], [ab, bc, ca]);
      else {
        let [p, q, r, pq, qr, rp] = [a, b, c, ab, bc, ca];
        while (!(pq >= 0 && rp < 0)) [p, q, r, pq, qr, rp] = [q, r, p, qr, rp, pq];
        if (qr >= 0) next.push([pq, q, qr], [p, pq, qr], [p, qr, r]);
        else next.push([p, pq, r], [pq, q, r]);
      }
    }
    if (next.length === tris.length) break;
    tris = next;
  }
  const g = new THREE.BufferGeometry(), pos = pts.flatMap((p) => bend(p.x, p.y).toArray());
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute(pts.flatMap((p) => [p.x, p.y]), 2));
  g.setIndex(tris.flat());
  g.computeVertexNormals();
  return g;
}
const face = (g, towards) => { // make a sheet face a point
  const p = V(), n = V(), v = V(); let sum = 0;
  for (let i = 0; i < g.attributes.position.count; i++) sum += n.fromBufferAttribute(g.attributes.normal, i).dot(v.copy(towards).sub(p.fromBufferAttribute(g.attributes.position, i)));
  if (sum < 0) { const ix = g.index.array; for (let i = 0; i < ix.length; i += 3) [ix[i], ix[i + 1]] = [ix[i + 1], ix[i]]; g.computeVertexNormals(); }
  return g;
};
const MIDDLE = V(0, 0.75, -0.4);

const sideWindows = [
  rounded([[0.74, 0.845], [0.27, 1.172], [-0.33, 1.188], [-0.36, 0.828]], 0.05),
  rounded([[-0.475, 0.828], [-0.455, 1.188], [-1.02, 1.172], [-1.27, 0.99], [-1.24, 0.84]], 0.05),
  rounded([[-1.42, 0.9], [-1.4, 1.0], [-1.5, 1.1], [-1.64, 1.07], [-1.74, 0.91]], 0.035),
];
const ribbon = (loop, a, b) => { // the inner edge of an opening
  const ring = [...loop, loop[0]];
  return grid([0, 1], ring.map((_, i) => i), (r, c) => (r ? b : a)(ring[c].x, ring[c].y));
};
for (const s of [-1, 1]) {
  const bend = (d = 0) => (z, y) => V(s * (wallX(y, z) + d), y, z);
  const outline = [[1.06, 0.79], [1.06, 0.845], [0.45, 1.245], [-1.72, 1.235], [-1.98, 0.86], [-1.98, 0.79]].map((p) => new THREE.Vector2(...p));
  add("pillar", face(sheet(outline, sideWindows, bend()), MIDDLE));
  for (const w of sideWindows) {
    const g = ribbon(w, bend(0), bend(0.045));
    add("rubber", g); const back = g.clone(); back.setIndex([...g.index.array].reverse()); back.computeVertexNormals(); add("rubber", back);
    add("rubber", tube(w.map((p) => bend(0.002)(p.x, p.y)), 0.0065, 120, 8, true));
    add("glass", sheet(w, [], bend(0.03), 0.2));
  }
}

// Doors: a soft top, a padded panel, an armrest and a pocket.
const doorIn = (y, z, a, b) => {
  const mid = step(a, a + 0.12, z) * (1 - step(b - 0.12, b, z));
  return 0.018 + 0.016 * step(0.79, 0.765, y) * step(0.7, 0.745, y) + 0.062 * mid * step(0.455, 0.515, y) * (1 - step(0.545, 0.575, y))
    + 0.012 * step(0.58, 0.6, y) * (1 - step(0.7, 0.725, y)) + 0.05 * mid * step(0.13, 0.17, y) * (1 - step(0.33, 0.39, y));
};
for (const s of [-1, 1]) for (const [a, b] of [[-0.405, 1.15], [-1.2, -0.42]]) {
  const point = (y, z) => V(s * (wallX(y, z) - doorIn(y, z, a, b) * (1 - 0.6 * step(b - 0.02, b, z))), y, z);
  const bands = [["plastic", 0.08, 0.575], ["doorLeather", 0.575, 0.727], ["softDark", 0.727, 0.832]];
  for (const [material, lo, hi] of bands) add(material, grid(range(lo, hi, Math.round((hi - lo) / 0.011)), range(a, b, Math.round((b - a) / 0.03)), (y, z) => y > 0.825 ? V(s * (wallX(y, z) + 0.01), y, z) : point(y, z), { flip: s < 0 }));
  const mid = (a + b) / 2, x = (y, z) => point(y, z).x;
  add("trim", tube(range(a + 0.05, b - 0.03, 14).map((z) => point(0.732, z).add(V(-s * 0.001, 0, 0))), 0.0045, 40, 8));
  const hz = b > 0 ? 0.3 : -0.62;
  add("plasticGloss", box(0.012, 0.05, 0.15, 0.006), at(x(0.655, hz) - s * 0.002, 0.655, hz));
  add("chrome", box(0.014, 0.018, 0.105, 0.007), at(x(0.655, hz) - s * 0.012, 0.658, hz));
  const sz = b > 0 ? 0.16 : -0.72;
  add("plasticGloss", box(0.062, 0.006, b > 0 ? 0.2 : 0.11, 0.003), at(x(0.53, sz) + s * 0.03, 0.5665, sz));
  for (let i = 0; i < (b > 0 ? 4 : 1); i++) add("plastic", box(0.02, 0.012, 0.03, 0.004), at(x(0.53, sz) + s * (b > 0 ? 0.018 + 0.026 * (i % 2) : 0.03), 0.571, sz + (b > 0 ? 0.03 + 0.045 * Math.floor(i / 2) : 0)));
  const sp = b > 0 ? 0.62 : -0.6, disc = new THREE.CylinderGeometry(0.078, 0.082, 0.012, 40);
  add("speaker", disc, at(x(0.26, sp) - s * 0.002, 0.255, sp, 0, 0, Math.PI / 2));
  add("rubber", new THREE.BoxGeometry(0.03, 0.72, 0.016), at(s * 0.735, 0.45, a - 0.0075));
}
for (const s of [-1, 1]) add("plastic", face(grid(range(0.08, 0.82, 24), range(-1.98, -1.2, 24), (y, z) => V(s * (wallX(y, z) - 0.02), y, z)), V(0, 0.5, -1.6)));

// Roof lining, with a soft roll towards the sides.
const roofY = (x, z) => 1.232 + 0.062 * (1 - Math.abs(x / 0.56) ** 2.6) - 0.05 * step(-0.2, 0.5, z) * 0.5 - 0.03 * step(-1.1, -1.75, z);
const roofEdge = (z) => wallX(1.232, z) + 0.004;
add("roof", face(grid(range(-1.72, 0.44, 64), range(-1, 1, 44), (z, u) => { const x = u * roofEdge(z); return V(x, roofY(x * (0.56 / roofEdge(z)), z), z); }, { uv: (z, u) => [u * 0.55, z] }), MIDDLE));
for (const s of [-1, 1]) {
  add("roofTrim", tube(range(-1.7, 0.44, 20).map((z) => V(s * (roofEdge(z) - 0.002), roofY(0.56, z) + 0.001, z)), 0.005, 60, 8));
  for (const z of [0.02, -0.72]) { // grab handles
    const x = s * (roofEdge(z) - 0.012), y = 1.226;
    add("handle", tube([V(x, y, z + 0.1), V(x - s * 0.03, y - 0.026, z + 0.075), V(x - s * 0.037, y - 0.033, z), V(x - s * 0.03, y - 0.026, z - 0.075), V(x, y, z - 0.1)], 0.0085, 40, 12));
    for (const e of [-1, 1]) add("handle", box(0.03, 0.03, 0.036, 0.009), at(x, y + 0.002, z + e * 0.1));
  }
}
add("handle", box(0.19, 0.028, 0.15, 0.014), at(0, roofY(0, 0.2) - 0.008, 0.2, 0.06)); // lamp unit
for (const s of [-1, 1]) add("lamp", box(0.062, 0.01, 0.05, 0.005), at(s * 0.048, roofY(0, 0.2) - 0.021, 0.19, 0.06));
add("plastic", box(0.05, 0.01, 0.03, 0.004), at(0, roofY(0, 0.2) - 0.021, 0.235, 0.06));
add("handle", box(0.14, 0.02, 0.075, 0.009), at(0, roofY(0, -0.72) - 0.006, -0.72));
add("lamp", box(0.1, 0.008, 0.045, 0.004), at(0, roofY(0, -0.72) - 0.015, -0.72));

// Tailgate with the rear window, and the luggage cover.
const tail = (x, v) => V(x, 0.8 + v * 0.425, -1.97 + v * 0.27);
const rearWindow = rounded([[-0.47, 0.17], [0.47, 0.17], [0.4, 0.86], [-0.4, 0.86]], 0.05);
add("pillar", face(sheet([[-0.7, 0], [0.7, 0], [0.55, 1.02], [-0.55, 1.02]].map((p) => new THREE.Vector2(...p)), [rearWindow], tail, 0.06), MIDDLE));
add("rubber", tube(rearWindow.map((p) => tail(p.x, p.y)), 0.007, 120, 8, true));
add("glass", sheet(rearWindow, [], (x, v) => tail(x, v).add(V(0, 0, -0.01)), 0.3));
add("softDark", box(1.3, 0.02, 0.52, 0.008), at(0, 0.83, -1.7));
// Close the roof down to the glass at both ends.
for (const [z, low, back] of [[0.44, 1.196, 0.05], [-1.72, 1.19, -0.02]]) {
  const g = grid(range(0, 1, 6), range(-1, 1, 44), (t, u) => { const x = u * roofEdge(z); return V(x, roofY(x * (0.56 / roofEdge(z)), z) * (1 - t) + low * t, z + back * t); });
  add("roofTrim", face(g, MIDDLE));
}

// Front belts on the centre pillar.
for (const s of [-1, 1]) {
  const a = V(s * (wallX(1.09, -0.4) - 0.016), 1.09, -0.412), b = V(s * (wallX(0.6, -0.4) - 0.045), 0.6, -0.43), c = V(s * 0.655, 0.16, -0.38);
  add("belt", face(grid(range(0, 1, 16), [-1, 1], (t, w) => (t < 0.5 ? a.clone().lerp(b, t * 2) : b.clone().lerp(c, t * 2 - 1)).add(V(0, 0, w * 0.0235)), { uv: (t, w) => [w * 0.0235, t] }), MIDDLE));
  add("plastic", box(0.024, 0.085, 0.066, 0.011), at(a.x + s * 0.004, 1.096, -0.412, 0, 0, s * 0.4));
}

// Floor, tunnel and mats.
const floorY = (x, z) => 0.075 + 0.13 * (1 - step(0.075, 0.17, Math.abs(x))) * step(-1, -0.6, z) + 0.34 * step(0.84, 1.14, z);
add("carpet", face(grid(range(-2, 1.14, 70), range(-0.75, 0.75, 50), (z, x) => V(x, floorY(x, z), z), { uv: (z, x) => [x, z] }), V(0, 5, 0)));
function mat(x, z, w, d) {
  const shape = rounded([[x - w / 2, z - d / 2], [x + w / 2, z - d / 2], [x + w / 2, z + d / 2], [x - w / 2, z + d / 2]], 0.05);
  const lift = (h) => (a, b) => V(a, floorY(a, b) + h, b);
  add("mat", face(sheet(shape, [], lift(0.015), 0.05), V(0, 5, 0)));
  add("matEdge", tube(shape.map((p) => lift(0.013)(p.x, p.y)), 0.0068, 140, 8, true));
}
mat(-0.43, 0.64, 0.46, 0.62); mat(0.43, 0.64, 0.46, 0.62);
mat(-0.42, -0.54, 0.46, 0.36); mat(0.42, -0.54, 0.46, 0.36);

// Centre console: tray, cup holders, gear lever and armrest.
add("plastic", box(0.215, 0.24, 1.02, 0.03), at(0, 0.275, 0.21));
add("plasticGloss", box(0.168, 0.012, 0.44, 0.005), at(0, 0.398, 0.34));
add("trim", tube(rounded([[-0.088, 0.115], [0.088, 0.115], [0.088, 0.565], [-0.088, 0.565]], 0.03).map((p) => V(p.x, 0.4, p.y)), 0.003, 120, 8, true));
for (const s of [-1, 1]) {
  add("rubber", new THREE.CylinderGeometry(0.036, 0.036, 0.003, 40), at(s * 0.041, 0.4045, 0.185));
  add("chrome", new THREE.TorusGeometry(0.037, 0.0028, 10, 48), at(s * 0.041, 0.406, 0.185, Math.PI / 2));
}
add("leatherDark", new THREE.CylinderGeometry(0.02, 0.05, 0.05, 32, 4), at(0, 0.425, 0.36));
add("chrome", new THREE.CylinderGeometry(0.008, 0.008, 0.07, 20), at(0, 0.47, 0.358, -0.1));
add("leatherDark", box(0.05, 0.078, 0.062, 0.022, 5), at(0, 0.522, 0.35, -0.2));
for (const i of [0, 1, 2, 3]) add("plastic", box(0.026, 0.008, 0.02, 0.003), at(-0.045 + i * 0.03, 0.406, 0.46));
add("leatherDark", box(0.198, 0.07, 0.36, 0.028, 5), at(0, 0.43, -0.13));
add("plastic", box(0.205, 0.05, 0.37, 0.016), at(0, 0.388, -0.13));
for (const s of [-1, 1]) add("plasticGloss", box(0.07, 0.034, 0.012, 0.005), at(s * 0.042, 0.31, -0.3));

// ------------------------------------------- everything ahead of the driver
group = "front";
const section = new THREE.CatmullRomCurve3([[1.09, 0.845], [0.95, 0.882], [0.8, 0.893], [0.715, 0.878], [0.69, 0.845], [0.703, 0.8], [0.725, 0.765], [0.715, 0.72], [0.672, 0.69], [0.668, 0.645], [0.705, 0.55], [0.775, 0.43], [0.9, 0.34], [1.08, 0.3]].map(([z, y]) => V(0, y, z)), false, "centripetal");
const dash = (k, x) => { // k runs from the windscreen (0) down to the feet (13)
  const p = section.getPoint(k / 13), low = step(8, 11, k);
  p.z += 0.02 * (x / 0.7) ** 2 * (k < 9 ? 1 : 0) + low * 0.03 * step(0.14, 0.2, Math.abs(x));
  p.y += -0.012 * Math.abs(x / 0.7) ** 3 * (k < 5 ? 1 : 0);
  return p.setX(x);
};
const wide = range(-0.718, 0.718, 60);
for (const [material, a, b, n] of [["softDark", 0, 5.4, 40], ["dashBand", 5.4, 7.9, 20], ["softDark", 7.9, 9.3, 10], ["plastic", 9.3, 13, 20]]) {
  const g = grid(range(a, b, n), wide, (k, x) => dash(k, x), { uv: (k, x) => [x, k * 0.05] });
  add(material, face(g, V(0, 1.0, -0.2)));
}
add("trim", tube(wide.map((x) => dash(7.9, x).add(V(0, 0, -0.001))), 0.0042, 100, 8));
add("trim", tube(wide.map((x) => dash(5.4, x).add(V(0, 0, -0.001))), 0.0025, 100, 8));
sew(wide.map((x) => dash(4.05, x)), wide.map(() => V(0, 0.55, -0.83)));
// Glove box line, lower centre and climate controls.
add("rubber", tube([V(0.16, 0.64, 0.668), V(0.17, 0.47, 0.745), V(0.4, 0.455, 0.76), V(0.61, 0.47, 0.755), V(0.62, 0.64, 0.68)].map((p) => p), 0.0016, 80, 6));
add("plastic", box(0.29, 0.25, 0.16, 0.03), at(0, 0.52, 0.765, 0.22));
add("plasticGloss", box(0.27, 0.062, 0.02, 0.006), at(0, 0.628, 0.669, 0.15));
add("climate", new THREE.PlaneGeometry(0.1, 0.034), at(0, 0.63, 0.6578, 0.15, Math.PI));
for (const s of [-1, 1]) {
  add("chrome", new THREE.CylinderGeometry(0.0215, 0.0225, 0.018, 48), at(s * 0.1, 0.63, 0.654, Math.PI / 2 + 0.15));
  add("plasticGloss", new THREE.CylinderGeometry(0.0175, 0.0175, 0.02, 48), at(s * 0.1, 0.63, 0.653, Math.PI / 2 + 0.15));
  for (let i = 0; i < 3; i++) add("trim", box(0.05, 0.008, 0.008, 0.003), at(s * (0.03 + 0) + (i - 1) * 0, 0.586 - i * 0.0, 0.672, 0.2));
}
// Air vents.
for (const [x, w] of [[-0.085, 0.15], [0.085, 0.15], [-0.63, 0.1], [0.63, 0.1]]) {
  const y = 0.745, z = dash(6.3, x).z - 0.006;
  add("rubber", box(w, 0.052, 0.02, 0.01), at(x, y, z));
  for (let i = 0; i < 4; i++) add("plastic", box(w - 0.014, 0.0035, 0.022, 0.0015), at(x, y - 0.0165 + i * 0.011, z - 0.007, 0.35));
  add("trim", tube(rounded([[-w / 2, -0.027], [w / 2, -0.027], [w / 2, 0.027], [-w / 2, 0.027]], 0.012).map((p) => V(x + p.x, y + p.y, z - 0.0115)), 0.002, 80, 6, true));
}
// Twin screens in one glass panel.
add("screenFrame", box(0.66, 0.142, 0.018, 0.012, 4), at(-0.255, 0.9, 0.688, 0.17));
for (const [name, x] of [["screenDriver", -0.418], ["screenMedia", -0.095]]) {
  const g = new THREE.PlaneGeometry(0.308, 0.122);
  add(name, g, at(x, 0.8985, 0.6782, 0.17, Math.PI));
}
// Steering wheel.
{
  const M = at(-0.365, 0.735, 0.545, 0.42), on = (m) => M.clone().multiply(m), R = 0.183;
  const rim = range(0, 1, 72).slice(0, -1).map((t) => { const a = t * Math.PI * 2; return V(Math.cos(a) * R, Math.max(Math.sin(a) * R, -R * 0.9), 0); });
  add("leatherDark", tube(rim, 0.0165, 120, 16, true), M);
  add("plastic", box(0.15, 0.105, 0.045, 0.035, 6), on(at(0, 0, 0.012)));
  add("softDark", box(0.13, 0.088, 0.02, 0.01, 6), on(at(0, 0.002, -0.012)));
  for (const s of [-1, 1]) {
    add("plasticGloss", box(0.085, 0.045, 0.018, 0.009), on(at(s * 0.11, 0.008, 0.004, 0, 0, s * 0.06)));
    for (let i = 0; i < 4; i++) add("plastic", box(0.017, 0.014, 0.008, 0.003), on(at(s * (0.094 + (i % 2) * 0.024), 0.018 - Math.floor(i / 2) * 0.02, -0.007)));
  }
  add("trim", box(0.026, 0.1, 0.014, 0.007), on(at(-0.03, -0.105, 0.006, 0, 0, 0.12)));
  add("trim", box(0.026, 0.1, 0.014, 0.007), on(at(0.03, -0.105, 0.006, 0, 0, -0.12)));
  add("chrome", new THREE.TorusGeometry(0.018, 0.0016, 8, 40), on(at(0, 0.004, -0.023)));
  add("plastic", new THREE.CylinderGeometry(0.05, 0.065, 0.2, 32), on(at(0, 0, 0.13, Math.PI / 2)));
  for (const s of [-1, 1]) add("plastic", tube([V(s * 0.05, 0.01, 0.06), V(s * 0.13, 0.02, 0.055), V(s * 0.19, 0.035, 0.045)], 0.0075, 20, 10), M);
}
// Mirror, sun visors, windscreen and bonnet.
add("plasticGloss", box(0.245, 0.062, 0.028, 0.02, 5), at(0, 1.115, 0.43, 0.12));
add("mirror", new THREE.PlaneGeometry(0.222, 0.046), at(0, 1.1135, 0.4155, 0.12, Math.PI));
add("plastic", tube([V(0, 1.12, 0.445), V(0, 1.16, 0.49), V(0, 1.19, 0.5)], 0.009, 12, 10));
for (const s of [-1, 1]) add("handle", box(0.36, 0.014, 0.145, 0.006), at(s * 0.31, 1.217, 0.375, 0.13));
const screen = (x, v) => V(x, 0.845 + v * 0.39, 1.06 - v * 0.62);
add("glass", grid(range(0, 1, 4), range(-1, 1, 8), (v, u) => screen(u * (0.72 - v * 0.16), v)));
add("paint", face(grid(range(1.09, 2.1, 30), range(-0.8, 0.8, 30), (z, x) => V(x, 0.845 - 0.1 * step(1.2, 2.3, z) - 0.12 * Math.abs(x / 0.8) ** 4 + 0.018 * step(0.3, 0.36, Math.abs(x)), z)), V(0, 5, 1)));
group = "cabin";
add("stitch", sg);

// Blocks daylight from leaking in below the windows. Not part of the picture.
export const blockers = [
  new THREE.BoxGeometry(1.7, 0.02, 3.4).applyMatrix4(at(0, 0.03, -0.45)), new THREE.BoxGeometry(1.7, 0.8, 0.02).applyMatrix4(at(0, 0.43, 1.16)),
  new THREE.BoxGeometry(1.7, 0.8, 0.02).applyMatrix4(at(0, 0.41, -2.02)), ...[-1, 1].map((s) => new THREE.BoxGeometry(0.02, 0.78, 3.2).applyMatrix4(at(s * 0.79, 0.41, -0.43))),
];
