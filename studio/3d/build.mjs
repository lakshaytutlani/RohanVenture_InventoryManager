// Works out how daylight falls in the cabin and writes static/studio/creta.glb.
//   npm install && npm run build
import * as THREE from "three";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";
import { writeFileSync } from "node:fs";
import { cpus } from "node:os";
import { fileURLToPath } from "node:url";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { MeshBVH } from "three-mesh-bvh";
import { Document, NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { meshopt } from "@gltf-transform/functions";
import { MeshoptEncoder, MeshoptDecoder } from "meshoptimizer";

const RAYS = Number(process.env.RAYS || 160), CLEAR = new Set(["glass"]);
// Surfaces that carry a grain or pattern and so need texture positions.
const PATTERNED = new Set(["seatInsert", "seatSide", "doorLeather", "leatherDark", "mat", "carpet", "roof", "belt", "softDark", "screenDriver", "screenMedia", "climate"]);
// How much light each kind of surface passes on to the next one.
const BOUNCE = { roof: 0.62, roofTrim: 0.6, handle: 0.55, seatInsert: 0.36, seatSide: 0.36, pillar: 0.4, paint: 0.6 };

// Daylight by direction: bright above, softer at the horizon, dim from the road.
const sky = (x, y, z) => (y > 0 ? 0.95 + 0.25 * y : 0.5 + 0.35 * Math.max(0, 1 + y * 5)) * (1 + 0.15 * z);

async function load() {
  const { parts, blockers } = await import("./model.mjs");
  const solid = parts.filter((p) => !CLEAR.has(p.material) && p.material !== "stitch");
  const strip = (g) => { const o = new THREE.BufferGeometry(); o.setAttribute("position", g.attributes.position.clone()); o.setIndex([...g.index.array]); return o; };
  const world = mergeGeometries([...solid.map((p) => strip(p.geometry)), ...blockers.map(strip)]);
  const bounce = new Float32Array(world.attributes.position.count).fill(0.2);
  let n = 0;
  for (const p of solid) { const c = p.geometry.attributes.position.count; bounce.fill(BOUNCE[p.material] ?? 0.24, n, n + c); n += c; }
  const all = parts.reduce((s, p) => s + p.geometry.attributes.position.count, 0), pos = new Float32Array(all * 3), nor = new Float32Array(all * 3);
  // Solid parts first, so a hit can look up the light already found there.
  const order = [...solid, ...parts.filter((p) => !solid.includes(p))];
  n = 0;
  for (const p of order) { pos.set(p.geometry.attributes.position.array, n * 3); nor.set(p.geometry.attributes.normal.array, n * 3); n += p.geometry.attributes.position.count; }
  const threads = all - parts.find((p) => p.material === "stitch").geometry.attributes.position.count; // stitches come last
  return { order, world, bounce, pos, nor, all, threads };
}

if (!isMainThread) {
  const { world, bounce, pos, nor, threads } = await load(), { light, known } = workerData;
  const bvh = new MeshBVH(world), first = new Float32Array(light), prior = new Float32Array(known), ray = new THREE.Ray(), ix = world.index.array;
  const nv = new THREE.Vector3(), t = new THREE.Vector3(), b = new THREE.Vector3(), o = new THREE.Vector3();
  const dirs = Array.from({ length: RAYS }, (_, i) => { const r = Math.sqrt((i + 0.5) / RAYS), a = i * 2.399963; return [r * Math.cos(a), r * Math.sin(a), Math.sqrt(1 - r * r)]; });
  parentPort.on("message", ({ from, to, pass }) => {
    for (let i = from; i < to; i++) {
      if (i >= threads && (i - threads) % 12 !== 4) continue; // one sample is enough for a whole stitch
      nv.fromArray(nor, i * 3).normalize();
      o.fromArray(pos, i * 3).addScaledVector(nv, 0.0025);
      t.set(1, 0, 0); if (Math.abs(nv.x) > 0.8) t.set(0, 1, 0);
      b.crossVectors(nv, t).normalize(); t.crossVectors(b, nv);
      let sum = 0;
      for (const [x, y, z] of dirs) {
        ray.origin.copy(o);
        ray.direction.set(0, 0, 0).addScaledVector(t, x).addScaledVector(b, y).addScaledVector(nv, z);
        const hit = bvh.raycastFirst(ray, THREE.DoubleSide);
        if (!hit) sum += sky(ray.direction.x, ray.direction.y, ray.direction.z);
        else if (pass) { const v = ix[hit.faceIndex * 3]; sum += (prior[v] + prior[ix[hit.faceIndex * 3 + 1]] + prior[ix[hit.faceIndex * 3 + 2]]) / 3 * bounce[v]; }
      }
      first[i] = sum / RAYS;
    }
    parentPort.postMessage(to - from);
  });
  parentPort.postMessage("ready");
} else {
  const started = Date.now(), { order, all, threads } = await load();
  const light = new SharedArrayBuffer(all * 4), known = new SharedArrayBuffer(all * 4), count = Math.max(2, cpus().length - 2);
  const workers = await Promise.all(Array.from({ length: count }, () => new Promise((done) => { const w = new Worker(fileURLToPath(import.meta.url), { workerData: { light, known } }); w.once("message", () => done(w)); })));
  for (const pass of [0, 1, 2]) {
    let next = 0;
    await Promise.all(workers.map((w) => new Promise((done) => {
      const more = () => { if (next >= all) return done(w.removeAllListeners("message")); const from = next; next = Math.min(all, next + 1500); w.postMessage({ from, to: next, pass }); };
      w.on("message", more); more();
    })));
    new Float32Array(known).set(new Float32Array(light));
  }
  workers.forEach((w) => w.terminate());

  // Even out the grain that a limited number of rays leaves behind.
  const found = new Float32Array(light);
  for (let i = threads; i < all; i++) found[i] = found[i - ((i - threads) % 12) + 4];
  let first = 0;
  for (const p of order) {
    const c = p.geometry.attributes.position.count, ix = p.geometry.index.array;
    if (p.material !== "stitch") for (let round = 0; round < (p.material === "roof" ? 60 : 8); round++) {
      const sum = new Float32Array(c), n = new Float32Array(c);
      for (let i = 0; i < ix.length; i += 3) for (let e = 0; e < 3; e++) { const a = ix[i + e], b = ix[i + ((e + 1) % 3)]; sum[a] += found[first + b]; sum[b] += found[first + a]; n[a]++; n[b]++; }
      for (let i = 0; i < c; i++) if (n[i]) found[first + i] = 0.4 * found[first + i] + 0.6 * (sum[i] / n[i]);
    }
    first += c;
  }

  const doc = new Document(), buffer = doc.createBuffer(), scene = doc.createScene("creta"), values = new Float32Array(light), materials = {}, merged = {};
  let n = 0;
  for (const p of order) {
    const g = p.geometry, c = g.attributes.position.count, rgba = new Float32Array(c * 4);
    for (let i = 0; i < c; i++) rgba.set([Math.min(1, Math.sqrt(values[n + i])), g.attributes.edge.getX(i), 0, 1], i * 4);
    n += c;
    const o = new THREE.BufferGeometry();
    for (const name of ["position", "normal", "uv"]) o.setAttribute(name, new THREE.BufferAttribute(Float32Array.from(g.attributes[name].array), g.attributes[name].itemSize));
    // Texture positions are in metres; the file needs 0 to 1, so viewer.mjs undoes this.
    const plain = !PATTERNED.has(p.material), picture = ["screenDriver", "screenMedia", "climate"].includes(p.material);
    o.attributes.uv.array.forEach((v, i, list) => { if (!picture) list[i] = plain ? 0 : Math.min(1, Math.max(0, (v + 2.5) / 5)); });
    o.setAttribute("color", new THREE.BufferAttribute(rgba, 4));
    o.setIndex([...g.index.array]);
    (merged[`${p.group}:${p.material}`] ||= []).push(o);
  }
  if (process.env.STATS) for (const [k, l] of Object.entries(merged)) console.log(k, l.reduce((s, g) => s + g.attributes.position.count, 0));
  let triangles = 0;
  for (const [name, list] of Object.entries(merged)) {
    const g = mergeGeometries(list), [where, material] = name.split(":");
    triangles += g.index.count / 3;
    const acc = (array, type) => doc.createAccessor().setBuffer(buffer).setType(type).setArray(array);
    const prim = doc.createPrimitive().setIndices(acc(new Uint32Array(g.index.array), "SCALAR")).setMaterial(materials[material] ||= doc.createMaterial(material).setBaseColorFactor([Object.keys(materials).length / 99, 0, 0, 1]))
      .setAttribute("POSITION", acc(g.attributes.position.array, "VEC3")).setAttribute("NORMAL", acc(g.attributes.normal.array, "VEC3"))
      .setAttribute("TEXCOORD_0", acc(g.attributes.uv.array, "VEC2")).setAttribute("COLOR_0", acc(g.attributes.color.array, "VEC4"));
    scene.addChild(doc.createNode(`${where}:${material}`).setMesh(doc.createMesh(name).addPrimitive(prim)));
  }
  await MeshoptEncoder.ready;
  await doc.transform(meshopt({ encoder: MeshoptEncoder, level: "medium", quantizePosition: 15, quantizeTexcoord: 16, quantizeColor: 8, quantizeNormal: 10 }));
  const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ "meshopt.encoder": MeshoptEncoder, "meshopt.decoder": MeshoptDecoder });
  const bytes = await io.writeBinary(doc), out = process.env.OUT || fileURLToPath(new URL("../../static/studio/creta.glb", import.meta.url));
  writeFileSync(out, bytes);
  console.log(`${all} points, ${Math.round(triangles)} triangles, ${(bytes.length / 1024).toFixed(0)} KB, ${((Date.now() - started) / 1000).toFixed(0)} s`);
}
