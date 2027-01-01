// Draws the car cabin for the Car Studio by recolouring a cabin photo.
//
// The page only uses createCabin(element, { base, onZone }) and the methods it
// returns, so a Three.js scene can replace this file:
//   setBody(name)   load the cabin for a body type (a key of BODIES)
//   update(look)    { design, seat, side, accent, roof, floor, texture }. accent is
//                   #rrggbb; seat, side, roof and floor are { hex, tile, size, shine }:
//                   tile is the address of a fabric photo, or missing for a plain colour;
//                   repeat is the matrix from a place on the photo to one on the tile
//   describe(text)  text for screen readers
//
// studio/build.py makes the files in static/studio/cabins: a neutral photo that
// holds the light and folds, a mask of the zones, and the seam lines. Seams are
// measured on a 2000 px wide photo, for the left seat; the right one mirrors it.

const BODIES = { hatchback: "hatch", sedan: "sedan", compact: "suv", suv: "suv", suv7: "suv7", offroad: "offroad" };
const W = 1600, H = 1206, UNIT = 2000 / W;
const ZONES = ["seats", "roof", "floor"];

const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const frac = (n) => n - Math.floor(n);
const clamp = (n) => Math.max(0, Math.min(1, n));

// Value of a line given as [[position, value], ...] in rising order.
function along(line, at) {
  if (at <= line[0][0]) return line[0][1];
  for (let i = 1; i < line.length; i++) {
    const [a, from] = line[i - 1], [b, to] = line[i];
    if (at <= b) return from + ((to - from) * (at - a)) / (b - a);
  }
  return line[line.length - 1][1];
}

// Each pattern takes a place on the fabric and returns [light, thread]:
// light is 1 for flat material, thread is how much stitching shows (0 to 1).
const PATTERNS = {
  diamond(x, y) {
    const a = x / 62 + y / 76, b = x / 62 - y / 76;
    const up = Math.sin(Math.PI * frac(a)), down = Math.sin(Math.PI * frac(b));
    const puff = Math.sqrt(up * down);
    const slope = Math.cos(Math.PI * frac(a)) * down - Math.cos(Math.PI * frac(b)) * up;
    const gap = Math.min(up, down), other = up < down ? b : a;
    return [0.66 + 0.42 * puff + 0.13 * slope, clamp(1.5 - gap * 14) * (frac(other * 7) < 0.62 ? 1 : 0)];
  },
  ribbed(x, y) {
    const at = frac(y / 40), puff = Math.sqrt(Math.sin(Math.PI * at));
    const edge = Math.min(at, 1 - at);
    return [0.64 + 0.4 * puff + 0.16 * (0.5 - at), clamp(1.6 - edge * 26) * (frac(x / 11) < 0.62 ? 1 : 0)];
  },
  perforated(x, y) {
    const row = Math.floor(y / 9.5), dx = (frac(x / 11 + (row % 2) / 2) - 0.5) * 11, dy = (frac(y / 9.5) - 0.5) * 9.5;
    return [1 - 0.62 * clamp(3.1 - Math.hypot(dx, dy)), 0];
  },
};

// Mat textures, on the floor seen in perspective.
const MATS = {
  plain: () => 1,
  barfi(x, y) {
    const up = Math.sin(Math.PI * frac(x + y)), down = Math.sin(Math.PI * frac(x - y));
    return 0.74 + 0.4 * Math.sqrt(up * down);
  },
  leaf(x, y) {
    const wave = Math.sin(Math.PI * 2 * y) * 0.24, at = frac(x + wave), other = frac(x - wave + 0.5);
    return 1.1 - 0.42 * Math.max(clamp(1 - Math.min(at, 1 - at) * 9), clamp(1 - Math.min(other, 1 - other) * 9));
  },
  chain(x, y) {
    const ring = (dx, dy) => clamp(1 - Math.abs(Math.hypot(dx, dy) - 0.42) * 9);
    return 0.82 + 0.34 * Math.max(ring(frac(x) - 0.5, frac(y) - 0.5), ring(frac(x + 0.5) - 0.5, frac(y + 0.5) - 0.5));
  },
};

// A fabric photo in steadily smaller copies, so that it stays clean where it is
// far away. Regular patterns repeat;
// others alternate with their mirror image, which hides the joins.
const TILE = 384;
function shrink(image) {
  const levels = [];
  for (let size = TILE; size >= 6; size /= 2) {
    const c = document.createElement("canvas");
    c.width = c.height = size;
    const x = c.getContext("2d", { willReadFrequently: true });
    x.imageSmoothingQuality = "high";
    x.drawImage(levels.length ? levels[levels.length - 1].canvas : image, 0, 0, size, size);
    levels.push({ size, canvas: c, data: x.getImageData(0, 0, size, size).data });
  }
  return levels;
}
const mirror = (n) => { n -= 2 * Math.floor(n / 2); return n > 1 ? 2 - n : n; };

// Writes the fabric's colour at u, v (in tiles) into out. step: tiles per pixel.
function sample(levels, repeat, u, v, step, out) {
  const { size, data } = levels[Math.max(0, Math.min(levels.length - 1, Math.round(Math.log2(step * TILE * (repeat ? Math.hypot(...repeat) * 0.7 : 1)))))];
  const s = repeat ? frac(u * repeat[0] + v * repeat[1]) : mirror(u), t = repeat ? frac(u * repeat[2] + v * repeat[3]) : mirror(v);
  const x = s * (size - 1), y = t * (size - 1), x0 = x | 0, y0 = y | 0;
  const fx = x - x0, fy = y - y0, right = x0 < size - 1 ? 4 : 0, down = y0 < size - 1 ? size * 4 : 0, i = (y0 * size + x0) * 4;
  for (let c = 0; c < 3; c++) {
    const top = data[i + c] + (data[i + right + c] - data[i + c]) * fx;
    const low = data[i + down + c] + (data[i + down + right + c] - data[i + down + c]) * fx;
    out[c] = top + (low - top) * fy;
  }
}

function createCabin(element, { base, onZone }) {
  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  canvas.setAttribute("role", "img");
  element.replaceChildren(canvas);
  const ctx = canvas.getContext("2d");
  const cabins = fetch(`${base}cabins.json`).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
  const loaded = {}, tiles = {};
  let current = null, look = null, wanted = "", queued = false;

  // The fabric photo, or null while it loads; the plain colour shows until then.
  function tileOf(fabric) {
    if (!fabric.tile) return null;
    if (!(fabric.tile in tiles)) {
      tiles[fabric.tile] = null;
      const image = new Image();
      image.src = fabric.tile;
      image.decode().then(() => { tiles[fabric.tile] = shrink(image); repaint(); }, () => { delete tiles[fabric.tile]; });
    }
    return tiles[fabric.tile];
  }

  async function pixels(file) {
    const image = new Image();
    image.src = base + file;
    await image.decode();
    const copy = document.createElement("canvas");
    copy.width = W;
    copy.height = H;
    const c = copy.getContext("2d", { willReadFrequently: true });
    c.drawImage(image, 0, 0, W, H);
    return c.getImageData(0, 0, W, H).data;
  }

  async function load(name) {
    const [all, photo, mask] = await Promise.all([cabins, pixels(`${name}.webp`), pixels(`${name}-mask.webp`)]);
    return { photo, mask, seams: all[name], sides: sidePanels(mask, all[name]), designs: {}, mats: {} };
  }

  // 1 where a front seat's side support is, for two-colour seats.
  function sidePanels(mask, { back, seat }) {
    const out = new Uint8Array(W * H);
    for (const part of [back, seat]) {
      const top = part.L[0][0], end = part === back ? seat.L[0][0] : H * UNIT;
      for (let row = Math.ceil(top / UNIT); row < Math.min(H, end / UNIT); row++) {
        const y = row * UNIT, left = along(part.L, y), right = along(part.R, y);
        // The rear bench shows past the seat's outer edge, so stop there.
        const edge = part === back ? along([[top, 815], [620, 828], [700, 842], [800, 850], [1000, 842]], y) : 900;
        for (let col = 0; col < W; col++) {
          const x = col < W / 2 ? col * UNIT : 2000 - col * UNIT;
          if (x < left || (x > right && x < edge)) out[row * W + col] = mask[(row * W + col) * 4] ? 1 : 0;
        }
      }
    }
    return out;
  }

  // Light and thread for the stitched middle panels, worked out once per design.
  function design(cabin, name) {
    if (cabin.designs[name]) return cabin.designs[name];
    const light = new Float32Array(W * H).fill(1), thread = new Float32Array(W * H), draw = PATTERNS[name];
    const put = (row, col, x, y, fade) => {
      const [l, t] = draw(x, y), i = row * W + col;
      light[i] = 1 + (l - 1) * fade;
      thread[i] = t * fade;
    };
    if (draw) {
      const { back, seat } = cabin.seams, yoke = Math.min(...back.yoke.map((p) => p[1]));
      const backEnd = seat.L[0][0], width = along(back.R, 800) - along(back.L, 800);
      for (let row = Math.floor(yoke / UNIT); row < H; row++) {
        const y = row * UNIT, part = y < backEnd ? back : seat;
        if (y > seat.L[seat.L.length - 1][0] + 6) break;
        const left = along(part.L, y), right = along(part.R, y);
        // The cushion top is seen at a low angle, so the pattern is squeezed there.
        const depth = part === back ? y - yoke : y < seat.lip ? (y - backEnd) * 2.1 : (seat.lip - backEnd) * 2.1 + (y - seat.lip) * 1.15;
        const size = part === back ? 1 : 1.2;
        for (let col = Math.floor(left / UNIT); col <= right / UNIT; col++) {
          const x = col * UNIT;
          let edge = Math.min(x - left, right - x);
          if (part === back) edge = Math.min(edge, y - along(back.yoke.map(([a, b]) => [a, b]), x), backEnd - y + 4);
          if (edge < 3) continue;
          const across = ((x - left) / (right - left) - 0.5) * width * size;
          const fade = clamp((edge - 3) / 7);
          put(row, col, across, depth, fade);
          put(row, W - 1 - col, across, depth, fade);
        }
      }
      // The rear seat is further away, so its pattern is smaller.
      for (let row = Math.floor(470 / UNIT); row < 900 / UNIT; row++) {
        for (let col = Math.floor(855 / UNIT); col < 1145 / UNIT; col++) {
          put(row, col, (col * UNIT - 1000) * 1.7, row * UNIT * 1.7, 0.7);
        }
      }
    }
    return (cabin.designs[name] = { light, thread });
  }

  function mats(cabin, name) {
    if (cabin.mats[name]) return cabin.mats[name];
    const light = new Float32Array(W * H).fill(1);
    for (let row = Math.floor(H * 0.55); row < H; row++) {
      const z = 1 / (row * UNIT - 620);
      for (let col = 0; col < W; col++) light[row * W + col] = MATS[name]((col * UNIT - 1000) * z * 22, z * 15000);
    }
    return (cabin.mats[name] = light);
  }

  function paint() {
    queued = false;
    if (!current || !look) return;
    const { photo, mask, seams, sides } = current, { light, thread } = design(current, look.design), floor = mats(current, look.texture);
    const parts = [look.seat, look.roof, look.floor, look.side], colours = parts.map((f) => rgb(f.hex)), cloth = parts.map(tileOf);
    const accent = rgb(look.accent), dual = look.design === "dual", woven = [0, 0, 0];
    const shine = [look.seat.shine, 10, 12, look.side.shine], backEnd = seams.seat.L[0][0], lip = seams.seat.lip;
    const image = ctx.createImageData(W, H), out = image.data;
    for (let i = 0, p = 0; p < W * H; p++, i += 4) {
      const seat = mask[i], roof = mask[i + 1], mat = mask[i + 2];
      const zone = seat >= roof && seat >= mat ? 0 : roof >= mat ? 1 : 2;
      const part = mask[i + zone] / 255;
      out[i + 3] = 255;
      if (!part) { out[i] = photo[i]; out[i + 1] = photo[i + 1]; out[i + 2] = photo[i + 2]; continue; }
      let shade = photo[i + 1] / seams.level[zone], stitch = 0;
      const side = zone === 0 && dual && sides[p] ? 3 : zone, tile = cloth[side];
      let colour = colours[side];
      if (tile) {
        // Where this point is on the fabric, in the units of the 2000 px photo.
        const X = (p % W) * UNIT - 1000, Y = Math.floor(p / W) * UNIT, { size, repeat } = parts[side];
        if (zone === 0) {
          const far = Math.abs(X) < 145 && Y < 900 ? 1.7 : 1; // the rear seat
          const down = far > 1 || Y < backEnd ? Y : Y < lip ? backEnd + (Y - backEnd) * 2.1 : backEnd + (lip - backEnd) * 2.1 + (Y - lip) * 1.15;
          // Start at the edge of each seat, so a large print is not mirrored there.
          const across = far > 1 ? X + 145 : X < 0 ? X + 830 : X - 145;
          sample(tile, repeat, (across * far) / size, ((down - (far > 1 ? 560 : 330)) * far) / size, (UNIT * far) / size, woven);
        } else {
          // Roof and floor run away from the camera, towards the middle.
          const z = 1 / Math.max(60, zone === 1 ? 640 - Y : Y - 620);
          sample(tile, repeat, (X * z * 620) / size, (420000 * z) / size, (UNIT * 420000 * z * z) / size, woven);
        }
        colour = woven;
      }
      if (zone === 0) {
        shade *= light[p];
        stitch = thread[p];
      } else if (zone === 2) shade *= floor[p];
      // Deeper folds, and a soft highlight that also shows on black.
      const body = shade < 1 ? shade ** 1.18 : 1 + (shade - 1) * 0.55, glow = Math.max(0, shade - 0.72) * shine[side];
      for (let c = 0; c < 3; c++) {
        let value = colour[c] * body + glow * (1 - colour[c] / 300);
        if (stitch) value += (accent[c] * Math.min(1, 0.45 + shade * 0.6) - value) * stitch * 0.85;
        out[i + c] = photo[i + c] + (value - photo[i + c]) * part;
      }
    }
    ctx.putImageData(image, 0, 0);
    if (!dual) seamThreads(seams);
  }

  // Top stitching beside the seams, in the accent colour.
  function seamThreads({ back, seat }) {
    const lines = [
      back.L.map(([y, x]) => [x - 8, y]), back.R.map(([y, x]) => [x + 8, y]),
      seat.L.map(([y, x]) => [x - 9, y + 2]), seat.R.map(([y, x]) => [x + 9, y + 2]),
      back.yoke.map(([x, y]) => [x, y - 9]),
    ];
    ctx.save();
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (const flip of [false, true]) {
      ctx.setTransform(flip ? -1 / UNIT : 1 / UNIT, 0, 0, 1 / UNIT, flip ? W : 0, 0);
      for (const line of lines) {
        const path = new Path2D();
        line.forEach(([x, y], n) => {
          if (!n) return path.moveTo(x, y);
          const next = line[n + 1];
          return next ? path.quadraticCurveTo(x, y, (x + next[0]) / 2, (y + next[1]) / 2) : path.lineTo(x, y);
        });
        ctx.setLineDash([]);
        ctx.strokeStyle = "rgba(0,0,0,.16)";
        ctx.lineWidth = 4.5;
        ctx.stroke(path);
        ctx.setLineDash([7, 5]);
        ctx.globalAlpha = 0.85;
        ctx.strokeStyle = look.accent;
        ctx.lineWidth = 2.3;
        ctx.stroke(path);
        ctx.globalAlpha = 1;
      }
    }
    ctx.restore();
  }

  function repaint() {
    if (!queued) { queued = true; requestAnimationFrame(paint); }
  }

  const zoneAt = (event) => {
    if (!current) return null;
    const box = canvas.getBoundingClientRect();
    const x = Math.floor(((event.clientX - box.left) / box.width) * W), y = Math.floor(((event.clientY - box.top) / box.height) * H);
    const i = (Math.min(H - 1, Math.max(0, y)) * W + Math.min(W - 1, Math.max(0, x))) * 4;
    const n = [0, 1, 2].find((z) => current.mask[i + z] > 127);
    return n === undefined ? null : ZONES[n];
  };
  canvas.addEventListener("click", (event) => { const zone = zoneAt(event); if (zone) onZone(zone); });
  canvas.addEventListener("mousemove", (event) => { canvas.style.cursor = zoneAt(event) ? "pointer" : ""; });

  return {
    async setBody(body) {
      const name = wanted = BODIES[body];
      element.dataset.state = "loading";
      try {
        const cabin = await (loaded[name] ||= load(name));
        if (wanted !== name) return;
        current = cabin;
        element.dataset.state = "ready";
        repaint();
      } catch {
        delete loaded[name];
        if (wanted === name) element.dataset.state = "failed";
      }
    },
    update(next) { look = { ...next }; repaint(); },
    describe(text) { canvas.setAttribute("aria-label", text); },
  };
}
