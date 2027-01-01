// The 3D cabin for the Car Studio. npm run build packs this file and the parts
// of three.js it needs into static/studio/cabin3d.js.
//
// createCabin3D(element, { url, grain, onZone, onReady, onFail }) returns
//   update(look)   { design, seat, accent, roof, floor, texture }, colours as #rrggbb
//   setView(name)  a key of VIEWS
//   describe(text) text for screen readers
//
// The model is static/studio/creta.glb. Its parts are found by material name, so
// an artist's model can replace it if it uses the same names (see build.mjs).
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";

// Camera place, the point it looks at, how wide it sees (degrees across), and
// how far it may turn. dash: show everything ahead of the driver; open: never.
const VIEWS = {
  front: { from: [0.1, 1.0, 1.2], to: [0, 0.66, -0.35], wide: 66, turn: 0.42, near: 0.75, far: 1.72 },
  close: { from: [0.14, 0.83, 0.42], to: [0.35, 0.6, -0.24], wide: 46, turn: 0.7, near: 0.3, far: 1.0 },
  rear: { from: [0, 1.02, -0.1], to: [0, 0.66, -1.25], wide: 80, turn: 0.3, near: 0.5, far: 1.25 },
  mats: { from: [0.3, 1.02, 1.16], to: [0.42, 0.14, 0.5], wide: 58, turn: 0.4, near: 0.55, far: 1.1, open: true },
  roof: { from: [0, 0.74, 0.5], to: [0, 1.13, -0.75], wide: 84, turn: 0.3, near: 0.7, far: 1.5, open: true },
  dash: { from: [0.02, 1.06, -0.72], to: [-0.06, 0.86, 0.6], wide: 76, turn: 0.28, near: 0.8, far: 1.55, dash: true },
};
const ZONE_OF = { seatInsert: "seats", seatSide: "seats", stitch: "seats", roof: "roof", roofTrim: "roof", mat: "floor", matEdge: "floor", carpet: "floor" };

// ------------------------------------------------------------ patterns
const frac = (n) => n - Math.floor(n), clamp = (n, a = 0, b = 1) => Math.max(a, Math.min(b, n));
const smooth = (a, b, n) => { const t = clamp((n - a) / (b - a)); return t * t * (3 - 2 * t); };
// Each pattern: one repeat in millimetres, and a function that gives
// [height in mm, mark] at a place. mark is thread, or a hole if holes is set.
const thread = (away, along_, pitch) => { // one line of stitching
  const s = Math.abs(frac(along_ / pitch) - 0.5) * 2;
  const on = (1 - smooth(0.55, 0.8, away)) * (1 - smooth(0.62, 0.78, s));
  return [on, on * (1 - 0.5 * s * s)];
};
const DESIGNS = {
  solid: { w: 40, h: 40, lift: 0, at: () => [0, 0] },
  diamond: { w: 62, h: 76, lift: 5.2, at(x, y) {
    const k = 62 * 76 / Math.hypot(62, 76), a = x / 62 + y / 76, b = x / 62 - y / 76;
    const da = Math.abs(a - Math.round(a)) * k, db = Math.abs(b - Math.round(b)) * k, near = Math.min(da, db);
    const puff = Math.sqrt(smooth(0, 23, da) * smooth(0, 23, db)) * 0.55 + 0.45 * smooth(0, 7, da) * smooth(0, 7, db);
    const [m, bump] = thread(near, (da < db ? b : a) * Math.hypot(62, 76) * 0.5, 4.086);
    return [puff * 5.2 + bump * 0.75, m];
  } },
  dual: { w: 40, h: 40, lift: 0, at: () => [0, 0] },
  perforated: { w: 10, h: 10, lift: 0, holes: true, at(x, y) {
    const d = Math.min(...[[0, 0], [10, 0], [0, 10], [10, 10], [5, 5]].map(([a, b]) => Math.hypot(x - a, y - b)));
    return [-0.5 * (1 - smooth(0.6, 1.15, d)), 1 - smooth(0.62, 0.95, d)];
  } },
  ribbed: { w: 24, h: 42, lift: 5.5, at(x, y) {
    const d = Math.min(y, 42 - y), puff = Math.sqrt(1 - (1 - clamp(d / 21)) ** 2) * 0.7 + 0.3 * smooth(0, 6, d);
    const [m, bump] = thread(d, x, 4);
    return [puff * 5.5 + bump * 0.75, m];
  } },
};
const MATS = {
  plain: { w: 24, h: 24, at: (x, y) => [0.25 * Math.sin((x / 24) * 12 * Math.PI) * Math.sin((y / 24) * 12 * Math.PI), 0] },
  barfi: { w: 60, h: 60, at(x, y) {
    const a = frac((x + y) / 60) * 42.4, b = frac((x - y) / 60) * 42.4, line = (n, at) => smooth(0, 2.6, Math.abs(n - at));
    const gap = Math.min(line(a, 4), line(a, 12), line(b, 4), line(b, 12));
    return [2.4 * Math.sqrt(gap), 0];
  } },
  leaf: { w: 56, h: 56, at(x, y) {
    let top = 0;
    for (const [cx, cy, s] of [[14, 14, 1], [42, 42, 1], [42, 14, -1], [14, 42, -1]]) {
      const dx = x - cx, dy = y - cy, u = (dx + s * dy) * 0.7071, v = (dx * s - dy) * 0.7071;
      const half = 3.6 * (1 - (u / 13) ** 2);
      if (half > 0) top = Math.max(top, smooth(0, 1.3, half - Math.abs(v)));
    }
    return [1.3 * top + 0.12 * Math.sin((x / 56) * 56 * Math.PI) * Math.sin((y / 56) * 56 * Math.PI), 0];
  } },
  chain: { w: 16, h: 20, at(x, y) {
    const col = Math.floor(x / 8), u = frac(x / 8), v = frac(y / 10 + (col % 2) / 2);
    return [1.5 * Math.sqrt(Math.sin(Math.PI * u) * Math.sin(Math.PI * v)), 0];
  } },
};

// A repeating texture: slope in red and green, height in blue, mark in alpha.
function weave({ w, h, lift, at }, size = 512) {
  const nx = size, ny = size, high = new Float32Array(nx * ny), mark = new Float32Array(nx * ny);
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) [high[j * nx + i], mark[j * nx + i]] = at(((i + 0.5) / nx) * w, ((j + 0.5) / ny) * h);
  return pack(high, mark, nx, ny, w, h, lift || 1);
}
function pack(high, mark, nx, ny, w, h, lift) {
  const data = new Uint8Array(nx * ny * 4), px = w / nx, py = h / ny;
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const g = (a, b) => high[((b + ny) % ny) * nx + ((a + nx) % nx)], o = (j * nx + i) * 4;
    const sx = (g(i + 1, j) - g(i - 1, j)) / (2 * px), sy = (g(i, j + 1) - g(i, j - 1)) / (2 * py);
    data[o] = clamp(0.5 + sx * 0.25) * 255; data[o + 1] = clamp(0.5 + sy * 0.25) * 255;
    data[o + 2] = clamp(high[j * nx + i] / lift) * 255; data[o + 3] = clamp(mark ? mark[j * nx + i] : 0) * 255;
  }
  const t = new THREE.DataTexture(data, nx, ny);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = 8;
  t.needsUpdate = true;
  t.userData = { size: new THREE.Vector2(w / 1000, h / 1000) };
  return t;
}
async function readGrain(url, mm) {
  const image = new Image();
  image.src = url;
  await image.decode();
  const c = document.createElement("canvas"), n = (c.width = c.height = image.width), ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(image, 0, 0);
  const px = ctx.getImageData(0, 0, n, n).data, high = new Float32Array(n * n);
  for (let i = 0; i < n * n; i++) high[i] = (px[i * 4] / 255) * 0.42;
  return pack(high, null, n, n, mm, mm, 1);
}

// ------------------------------------------------------------ shading
// Adds to a standard material: the daylight stored in the model, leather grain,
// and a pattern with thread. All sizes are in metres.
function dress(material, { grain, grainDepth = 1, pattern, accent, lift, holes, day }) {
  const u = { tGrain: { value: grain || null }, uGrain: { value: grain ? grain.userData.size : new THREE.Vector2(1, 1) }, uDepth: { value: grainDepth },
    tPattern: { value: pattern || null }, uPattern: { value: pattern ? pattern.userData.size : new THREE.Vector2(1, 1) }, uThread: { value: accent || new THREE.Color() },
    uLift: { value: lift || 0 }, uHoles: { value: holes ? 1 : 0 }, uDay: day };
  material.userData.u = u;
  material.defines = { ...material.defines, ...(grain && { GRAIN: 1 }), ...(pattern && { PATTERN: 1 }) };
  material.onBeforeCompile = (s) => {
    Object.assign(s.uniforms, u);
    s.vertexShader = s.vertexShader
      .replace("#include <common>", `#include <common>
        attribute vec4 color; attribute vec2 uv; varying vec2 vMetres; varying vec2 vBake;
        uniform sampler2D tPattern; uniform vec2 uPattern; uniform float uLift;`.replace("attribute vec2 uv;", ""))
      .replace("#include <begin_vertex>", `#include <begin_vertex>
        vMetres = uv * 5.0 - 2.5; vBake = color.rg;
        #ifdef PATTERN
          transformed += normalize(objectNormal) * (texture2D(tPattern, vMetres / uPattern).b - 0.5) * uLift * color.g;
        #endif`);
    s.fragmentShader = s.fragmentShader
      .replace("#include <common>", `#include <common>
        varying vec2 vMetres; varying vec2 vBake;
        uniform sampler2D tGrain, tPattern; uniform vec2 uGrain, uPattern; uniform float uDepth, uHoles, uDay; uniform vec3 uThread;
        float mark = 0.0, shade = 1.0;`)
      .replace("#include <normal_fragment_maps>", `
        vec2 slope = vec2(0.0);
        #ifdef PATTERN
          vec4 pat = texture2D(tPattern, vMetres / uPattern);
          slope += (pat.rg - 0.5) * 4.0 * vBake.g;
          mark = pat.a * smoothstep(0.1, 0.6, vBake.g);
        #endif
        #ifdef GRAIN
          slope += (texture2D(tGrain, vMetres / uGrain).rg - 0.5) * 4.0 * uDepth * (1.0 - mark);
        #endif
        #if defined(PATTERN) || defined(GRAIN)
          vec3 dpx = dFdx(-vViewPosition), dpy = dFdy(-vViewPosition); vec2 dux = dFdx(vMetres), duy = dFdy(vMetres);
          vec3 T = dpx * duy.y - dpy * dux.y, B = dpy * dux.x - dpx * duy.x; float det = dux.x * duy.y - duy.x * dux.y;
          if (abs(det) > 1e-14) { T = normalize(T * sign(det)); B = normalize(B * sign(det)); normal = normalize(normal - T * slope.x - B * slope.y); }
        #endif`)
      .replace("#include <lights_physical_fragment>", `
        #ifdef PATTERN
          diffuseColor.rgb = mix(diffuseColor.rgb, mix(uThread, diffuseColor.rgb * 0.06, uHoles), mark);
          roughnessFactor = mix(roughnessFactor, 0.75, mark);
          shade = mix(1.0, mix(0.55, 1.0, smoothstep(0.0, 0.55, pat.b)), step(0.0001, uPatternLift()) * vBake.g);
        #endif
        #include <lights_physical_fragment>`.replace("step(0.0001, uPatternLift())", "uLifted"))
      .replace("uniform vec3 uThread;", "uniform vec3 uThread; uniform float uLifted;")
      .replace("#include <aomap_fragment>", `
        vec3 flatN = normalize(vNormal) * faceDirection;
        float turn = dot(getIBLIrradiance(normal), vec3(0.333)) / max(0.001, dot(getIBLIrradiance(flatN), vec3(0.333)));
        float lit = pow(vBake.r, 1.3);
        reflectedLight.indirectDiffuse = material.diffuseColor * lit * uDay * clamp(pow(turn, 1.35), 0.3, 2.2) * mix(shade, 1.0, mark);
        float spec = smoothstep(0.0, 0.34, lit) * mix(0.4, 1.0, shade) * (1.0 - 0.7 * mark);
        reflectedLight.indirectSpecular *= spec;
        #ifdef USE_SHEEN
          sheenSpecularIndirect *= spec;
        #endif
        #ifdef USE_CLEARCOAT
          clearcoatSpecularIndirect *= spec;
        #endif`);
    s.uniforms.uLifted = u.uLifted = u.uLifted || { value: lift ? 1 : 0 };
  };
  material.customProgramCacheKey = () => `dress${grain ? 1 : 0}${pattern ? 1 : 0}`;
  return material;
}

// What the leather reflects: bright windows between dark pillars.
function cabinGlow(renderer) {
  const scene = new THREE.Scene();
  scene.add(new THREE.Mesh(new THREE.SphereGeometry(5, 64, 48), new THREE.ShaderMaterial({ side: THREE.BackSide, vertexShader: "varying vec3 d; void main(){ d = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }", fragmentShader: `varying vec3 d;
    float box(float a, float b, float s, float v){ return smoothstep(a - s, a + s, v) * (1.0 - smoothstep(b - s, b + s, v)); }
    void main(){ vec3 n = normalize(d); float a = abs(atan(n.x, n.z)), h = n.y;
      float windows = box(0.0, 0.7, 0.05, a) * box(0.05, 0.62, 0.04, h) + box(0.98, 1.72, 0.04, a) * box(0.06, 0.5, 0.04, h) + box(1.86, 2.4, 0.04, a) * box(0.08, 0.46, 0.04, h) + box(2.72, 3.2, 0.05, a) * box(0.1, 0.36, 0.04, h);
      vec3 c = mix(vec3(0.05), vec3(0.3, 0.29, 0.27), smoothstep(0.35, 0.8, h)); c = mix(c, vec3(2.3, 2.45, 2.65), clamp(windows, 0.0, 1.0)); gl_FragColor = vec4(c, 1.0); }` })));
  const maker = new THREE.PMREMGenerator(renderer), map = maker.fromScene(scene, 0.012).texture;
  maker.dispose();
  return map;
}
function outdoors() { // a soft, out-of-focus street on a bright day
  return new THREE.Mesh(new THREE.SphereGeometry(40, 64, 32), new THREE.ShaderMaterial({ side: THREE.BackSide, depthWrite: false, toneMapped: false, vertexShader: "varying vec3 d; void main(){ d = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }", fragmentShader: `varying vec3 d;
    float n1(float x){ return 0.5 + 0.2 * sin(x * 3.0 + 1.0) + 0.17 * sin(x * 7.0 + 2.3) + 0.1 * sin(x * 13.0); }
    void main(){ vec3 n = normalize(d); float a = atan(n.x, n.z), h = n.y;
      vec3 c = mix(vec3(1.0, 1.0, 0.99), vec3(0.58, 0.76, 0.97), smoothstep(0.02, 0.75, h));
      c = mix(c, mix(vec3(0.5, 0.6, 0.45), vec3(0.74, 0.79, 0.72), n1(a * 2.0)), 0.7 * (1.0 - smoothstep(-0.02, 0.1, h - 0.16 * n1(a))));
      c = mix(c, mix(vec3(0.78, 0.78, 0.77), vec3(0.6, 0.6, 0.61), smoothstep(-0.05, -0.5, h)), 1.0 - smoothstep(-0.07, 0.0, h)); gl_FragColor = vec4(c, 1.0); }` }));
}

// ------------------------------------------------------------ screens
function display(w, h, draw) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const x = c.getContext("2d");
  x.fillStyle = "#05070a"; x.fillRect(0, 0, w, h);
  draw(x, w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return new THREE.MeshBasicMaterial({ map: t, toneMapped: false });
}
const label = (x, text, px, left, top, colour = "#e9eef5", align = "center", weight = 500) => { x.font = `${weight} ${px}px -apple-system, "Segoe UI", Roboto, sans-serif`; x.textAlign = align; x.textBaseline = "middle"; x.fillStyle = colour; x.fillText(text, left, top); };
const SCREENS = {
  screenDriver: () => display(1024, 406, (x, w, h) => {
    for (const [cx, part, big, small] of [[200, 0.35, "0", "km/h"], [824, 0.18, "P", "1.0 x1000"]]) {
      x.lineWidth = 12; x.strokeStyle = "#1c2733"; x.beginPath(); x.arc(cx, h / 2, 140, 2.3, 7.1); x.stroke();
      x.strokeStyle = "#5fb4e8"; x.beginPath(); x.arc(cx, h / 2, 140, 2.3, 2.3 + part); x.stroke();
      for (let i = 0; i <= 12; i++) { const a = 2.3 + i * 0.4; x.lineWidth = 3; x.strokeStyle = "#7d8894"; x.beginPath(); x.moveTo(cx + Math.cos(a) * 112, h / 2 + Math.sin(a) * 112); x.lineTo(cx + Math.cos(a) * 124, h / 2 + Math.sin(a) * 124); x.stroke(); }
      label(x, big, 92, cx, h / 2 - 6, "#fff", "center", 600); label(x, small, 24, cx, h / 2 + 62, "#9aa7b4");
    }
    label(x, "10:10", 38, w / 2, 60); label(x, "27°C", 26, w / 2, 102, "#9aa7b4"); label(x, "Good morning", 32, w / 2, h / 2 + 6); label(x, "512 km to empty", 24, w / 2, h - 62, "#9aa7b4");
  }),
  screenMedia: () => display(1024, 406, (x, w, h) => {
    x.fillStyle = "#111a22"; x.fillRect(0, 0, 640, h);
    x.strokeStyle = "#22303b"; x.lineWidth = 16; for (const p of [[0, 90, 640, 170], [0, 300, 640, 250], [150, 0, 210, 406], [470, 0, 430, 406]]) { x.beginPath(); x.moveTo(p[0], p[1]); x.lineTo(p[2], p[3]); x.stroke(); }
    x.strokeStyle = "#4da3e0"; x.lineWidth = 12; x.lineJoin = "round"; x.beginPath(); x.moveTo(185, 406); x.lineTo(195, 284); x.lineTo(447, 262); x.lineTo(460, 130); x.stroke();
    x.fillStyle = "#fff"; x.beginPath(); x.arc(195, 284, 15, 0, 7); x.fill();
    x.fillStyle = "#17202a"; x.beginPath(); x.roundRect(664, 24, 336, 210, 20); x.fill(); x.fillStyle = "#a9683b"; x.beginPath(); x.roundRect(688, 50, 96, 96, 14); x.fill();
    label(x, "Morning Drive", 28, 806, 82, "#fff", "left", 600); label(x, "Radio", 23, 806, 118, "#9aa7b4", "left"); x.fillStyle = "#33414f"; x.fillRect(688, 182, 288, 6); x.fillStyle = "#5fb4e8"; x.fillRect(688, 182, 120, 6);
    for (const [i, t] of ["Map", "Phone", "Car"].entries()) { x.fillStyle = "#17202a"; x.beginPath(); x.roundRect(664 + i * 116, 258, 104, 124, 18); x.fill(); label(x, t, 23, 716 + i * 116, 320); }
  }),
  climate: () => display(512, 174, (x, w, h) => { label(x, "24.0°", 78, w / 2, h / 2 - 14, "#fff", "center", 600); label(x, "AUTO", 28, w / 2, h - 34, "#5fb4e8"); }),
};

// ------------------------------------------------------------ the viewer
export function createCabin3D(element, { url, grain: grainUrl, onZone = () => {}, onReady = () => {}, onFail = () => {} }) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" }); // throws without WebGL
  const canvas = renderer.domElement, scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(50, 1.3, 0.03, 80);
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches, day = { value: 1.9 };
  canvas.className = "cabin3d";
  canvas.setAttribute("role", "img");
  canvas.tabIndex = 0;
  element.append(canvas);
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.shadowMap.autoUpdate = false;
  scene.environment = cabinGlow(renderer);
  scene.environmentIntensity = 0.85;
  scene.add(outdoors());
  const sun = new THREE.DirectionalLight("#fff1dc", 2.6);
  sun.position.set(2.6, 2.9, 2.3);
  sun.target.position.set(0, 0.5, -0.2);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -2, right: 2, top: 2, bottom: -2, near: 0.5, far: 9 });
  sun.shadow.bias = -0.0006; sun.shadow.normalBias = 0.006; sun.shadow.radius = 5;
  scene.add(sun, sun.target);

  const controls = new OrbitControls(camera, canvas);
  Object.assign(controls, { enableDamping: !calm, dampingFactor: 0.07, enablePan: false, rotateSpeed: 0.45, zoomSpeed: 0.7 });
  canvas.style.touchAction = "pan-y"; // a phone can still scroll the page past the car
  // The wheel scrolls the page until the car has been touched.
  controls.enableZoom = false;
  canvas.addEventListener("pointerdown", () => { controls.enableZoom = true; });
  canvas.addEventListener("pointerleave", () => { controls.enableZoom = false; });
  canvas.addEventListener("wheel", (e) => { if (e.ctrlKey) controls.enableZoom = true; }, { capture: true, passive: true });

  const mats = {}, colours = {}, front = [], pickable = [], woven = {}, cache = (kind, key) => (woven[kind + key] ||= weave((kind === "seat" ? DESIGNS : MATS)[key]));
  let view = "front", look = null, ready = false, dirty = true, moving = null, fading = null;
  const poke = () => { dirty = true; };

  function build(grain) {
    const low = { get value() { return day.value * 3.4; } }; // the footwell is dark in real life; light it so mats can be judged
    const std = (colour, roughness, more = {}, light = day) => dress(new THREE.MeshPhysicalMaterial({ color: colour, roughness, ...more }), { day: light });
    const leather = (extra = {}) => dress(new THREE.MeshPhysicalMaterial({ roughness: 0.5, specularIntensity: 0.85, clearcoat: 0.06, clearcoatRoughness: 0.42 }), { grain, day, ...extra });
    const bright = { get value() { return day.value * 1.55; } }; // pale fabric overhead catches light from every window
    Object.assign(mats, {
      seatInsert: leather({ pattern: cache("seat", "diamond"), accent: new THREE.Color(), lift: 0.005 }), seatSide: leather(), stitch: std("#fff", 0.65),
      doorLeather: leather({ grainDepth: 0.8 }), leatherDark: leather({ grainDepth: 0.8 }), softDark: dress(new THREE.MeshPhysicalMaterial({ color: "#36373b", roughness: 0.66 }), { grain, grainDepth: 0.7, day }),
      roof: std("#fff", 0.95, { specularIntensity: 0.25, sheen: 0.25, sheenRoughness: 0.8 }, bright), roofTrim: std("#fff", 0.9, { specularIntensity: 0.3 }, bright), handle: std("#b9b4aa", 0.6), pillar: std("#a39f97", 0.8, {}, bright),
      mat: dress(new THREE.MeshPhysicalMaterial({ roughness: 0.62 }), { grain, grainDepth: 0.6, pattern: cache("mat", "barfi"), lift: 0.001, day: low }), matEdge: std("#fff", 0.6, {}, low), carpet: std("#2b2b2e", 1, { specularIntensity: 0.1 }, low),
      plastic: std("#3d3e42", 0.62), plasticGloss: std("#0c0c0e", 0.16), trim: std("#85878b", 0.34, { metalness: 0.9 }), chrome: std("#a3a6aa", 0.2, { metalness: 1 }), metal: std("#77797c", 0.4, { metalness: 0.9 }),
      dashBand: std("#8b857b", 0.55), rubber: std("#0e0e10", 0.75), speaker: std("#151517", 0.7), red: std("#c0161c", 0.4), belt: std("#1a1a1d", 0.85), lamp: std("#f4f1ea", 0.35), screenFrame: std("#050506", 0.1),
      mirror: new THREE.MeshStandardMaterial({ color: "#7c8388", metalness: 1, roughness: 0.03 }), paint: new THREE.MeshPhysicalMaterial({ color: "#d9dcdf", roughness: 0.35, clearcoat: 1, clearcoatRoughness: 0.05 }),
      glass: new THREE.MeshPhysicalMaterial({ color: "#31403c", transparent: true, opacity: 0.06, roughness: 0.03, side: THREE.DoubleSide, depthWrite: false }),
      ...Object.fromEntries(Object.entries(SCREENS).map(([name, make]) => [name, make()])),
    });
    mats.doorLeather.color.set("#57565a"); mats.leatherDark.color.set("#26262a");
    for (const name of ["seatInsert", "seatSide", "stitch", "roof", "roofTrim", "mat", "matEdge"]) colours[name] = { at: mats[name].color, to: new THREE.Color() };
    colours.thread = { at: mats.seatInsert.userData.u.uThread.value, to: new THREE.Color() };
  }

  function frame() {
    requestAnimationFrame(frame);
    if (!ready) return;
    const now = performance.now();
    if (moving) {
      const t = clamp((now - moving.start) / moving.time), k = t * t * (3 - 2 * t);
      camera.position.lerpVectors(moving.a, moving.b, k); controls.target.lerpVectors(moving.c, moving.d, k);
      moving.wide = moving.w0 + (moving.w1 - moving.w0) * k; lens(moving.wide); camera.lookAt(controls.target);
      if (t === 1) { moving = null; limit(); }
      dirty = true;
    } else if (controls.update()) dirty = true;
    if (fading !== null) {
      const t = clamp((now - fading) / 260);
      for (const c of Object.values(colours)) c.at.lerp(c.to, t === 1 ? 1 : 0.22);
      if (t === 1) fading = null;
      dirty = true;
    }
    if (!dirty) return;
    dirty = false;
    // Stay inside the car.
    camera.position.set(clamp(camera.position.x, -0.6, 0.6), clamp(camera.position.y, 0.35, 1.17), clamp(camera.position.z, -1.2, 1.32));
    const showDash = VIEWS[view].dash || (!VIEWS[view].open && !moving && camera.position.z < 0.3);
    for (const o of front) o.visible = showDash;
    renderer.render(scene, camera);
  }
  let across = VIEWS.front.wide;
  function lens(wide = across) { across = wide; camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(wide) / 2) / camera.aspect)); camera.updateProjectionMatrix(); }
  function limit() {
    const v = VIEWS[view], a = new THREE.Spherical().setFromVector3(new THREE.Vector3(...v.from).sub(new THREE.Vector3(...v.to)));
    Object.assign(controls, { minAzimuthAngle: a.theta - v.turn, maxAzimuthAngle: a.theta + v.turn, minPolarAngle: a.phi - 0.16, maxPolarAngle: a.phi + 0.3, minDistance: v.near, maxDistance: v.far, enabled: true });
  }
  function setView(name, jump = calm) {
    if (!VIEWS[name]) return;
    view = name;
    const v = VIEWS[name], b = new THREE.Vector3(...v.from), d = new THREE.Vector3(...v.to);
    controls.enabled = false;
    Object.assign(controls, { minAzimuthAngle: -Infinity, maxAzimuthAngle: Infinity, minPolarAngle: 0, maxPolarAngle: Math.PI, minDistance: 0, maxDistance: 99 });
    moving = { a: camera.position.clone(), b, c: controls.target.clone(), d, w0: across, w1: v.wide, start: performance.now(), time: jump ? 1 : 1100 };
    poke();
  }
  function resize() {
    const w = element.clientWidth, h = element.clientHeight;
    if (!w || !h) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, w < 600 ? 1.75 : 2));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    lens();
    poke();
  }

  function apply() {
    if (!look || !mats.seatInsert) return;
    const dual = look.design === "dual", set = (name, hex) => colours[name].to.set(hex);
    set("seatInsert", look.seat); set("seatSide", dual ? look.accent : look.seat); set("stitch", dual ? look.seat : look.accent); set("thread", look.accent);
    set("roof", look.roof); set("roofTrim", look.roof); set("mat", look.floor); set("matEdge", look.floor); colours.matEdge.to.multiplyScalar(0.6);
    const d = DESIGNS[look.design], u = mats.seatInsert.userData.u, t = cache("seat", look.design);
    u.tPattern.value = t; u.uPattern.value = t.userData.size; u.uLift.value = (d.lift * 0.8) / 1000; u.uHoles.value = d.holes ? 1 : 0; (u.uLifted ||= {}).value = d.lift ? 1 : 0;
    const m = cache("mat", look.texture), f = mats.mat.userData.u;
    f.tPattern.value = m; f.uPattern.value = m.userData.size;
    fading = performance.now() - (ready ? 0 : 1000);
    poke();
  }

  // A tap, not a drag, picks the part under the finger.
  let down = null;
  canvas.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
  canvas.addEventListener("pointerup", (e) => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
    const r = canvas.getBoundingClientRect(), ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), camera);
    const hit = ray.intersectObjects(pickable.filter((o) => o.visible), false)[0], zone = hit && ZONE_OF[hit.object.userData.part];
    if (zone) onZone(zone);
  });
  canvas.addEventListener("keydown", (e) => {
    const turn = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!turn || moving) return;
    e.preventDefault();
    const s = new THREE.Spherical().setFromVector3(camera.position.clone().sub(controls.target));
    s.theta = clamp(s.theta + turn[0] * 0.08, controls.minAzimuthAngle, controls.maxAzimuthAngle); s.phi = clamp(s.phi + turn[1] * 0.05, controls.minPolarAngle, controls.maxPolarAngle);
    camera.position.setFromSpherical(s).add(controls.target); poke();
  });
  canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); ready = false; onFail(); });
  new ResizeObserver(resize).observe(element);

  Promise.all([new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync(url), readGrain(grainUrl, 62)]).then(([model, grain]) => {
    build(grain);
    model.scene.traverse((o) => {
      if (!o.isMesh) return;
      const part = o.material.name;
      o.userData.part = part;
      o.material = mats[part] || mats.plastic;
      o.castShadow = part !== "glass"; o.receiveShadow = part !== "glass";
      if ((o.name || o.parent.name).startsWith("front")) front.push(o);
      if (part !== "glass") pickable.push(o);
    });
    scene.add(model.scene);
    apply(); resize();
    camera.position.set(...VIEWS[view].from); controls.target.set(...VIEWS[view].to); lens(VIEWS[view].wide); setView(view, true);
    renderer.shadowMap.needsUpdate = true;
    for (const o of front) o.visible = true;
    return renderer.compileAsync(scene, camera).then(() => { renderer.render(scene, camera); ready = true; poke(); onReady(); });
  }).catch((error) => { console.error(error); canvas.remove(); onFail(); });
  requestAnimationFrame(frame);

  return {
    update(next) { look = { ...next }; apply(); },
    setView,
    describe(text) { canvas.setAttribute("aria-label", text); },
    canvas,
    debug: { camera, controls, renderer, scene, sun, mats, day, poke, VIEWS, limit },
  };
}
window.createCabin3D = createCabin3D;
