// Car Studio page: choices, saved state and summary. cabin.js draws the photo
// cabins; cabin3d.js draws the cars listed in MODELS_3D in real 3D.

// body is a key of BODIES in cabin.js. To add a car, add a line here.
const CARS = {
  Hyundai: [["Creta", "suv", "SUV, 5 seats"], ["Venue", "compact", "Compact SUV, 5 seats"], ["Verna", "sedan", "Sedan, 5 seats"]],
  "Maruti Suzuki": [["Swift", "hatchback", "Hatchback, 5 seats"], ["Brezza", "compact", "Compact SUV, 5 seats"], ["Grand Vitara", "suv", "SUV, 5 seats"]],
  "Tata Motors": [["Nexon", "compact", "Compact SUV, 5 seats"], ["Harrier", "suv", "SUV, 5 seats"], ["Punch", "hatchback", "Micro SUV, 5 seats"]],
  Mahindra: [["XUV700", "suv7", "SUV, up to 7 seats"], ["Scorpio-N", "suv7", "SUV, up to 7 seats"], ["Thar", "offroad", "Off-roader, 4 seats"]],
};

const MODELS_3D = {}; // switched off for now; "Hyundai Creta": "creta.glb" turns it back on
const VIEWS = { front: "Front", close: "Close-up", rear: "Back", mats: "Mats", dash: "Dashboard" };
const ZONE_VIEW = { seats: "front", roof: "roof", floor: "mats" };

// Thread colours, and names for the plain colours saved by older versions.
const COLOURS = [
  ["Charcoal Black", "#1f1f22"], ["Slate Grey", "#6c737a"], ["Light Grey", "#c4c3be"], ["Ivory", "#ebe4d5"],
  ["Beige", "#cdb898"], ["Tan Cognac", "#a9683b"], ["Saddle Brown", "#7a4a2b"], ["Espresso", "#3e2c24"],
  ["Wine Red", "#6e1f2b"], ["Cherry Red", "#b3202c"], ["Olive Green", "#5c6142"], ["Navy Blue", "#26344f"],
];

// Every fabric in the catalogues, with its own photo. The list comes from
// catalogues/build.py. A fabric is saved as "range/code".
const FABRICS = JSON.parse(document.getElementById("fabrics").textContent)
  .sort((a, b) => a.file.localeCompare(b.file))
  .map((f) => ({ ...f, id: `${f.range}/${f.code}`, title: f.name ? `${f.code} ${f.name}` : f.code }));
const BY_ID = Object.fromEntries(FABRICS.map((f) => [f.id, f]));
const MAT = "Matting", ROOF = "Auto Roof Fabric";
const rangesFor = (part) => [...new Set(FABRICS.map((f) => f.range))].filter((r) => (part === "roof" ? r === ROOF : part === "floor" ? r === MAT : r !== ROOF && r !== MAT));
// How much of the cabin one photo covers, and how much the fabric shines.
const SIZE = { [ROOF]: 230, [MAT]: 185, "Bus Fabric": 690, "BMD Car Fabric": 300, "Embroidered Leatherette": 330, Velvet: 300, "Turkish Print Suede": 560 };
const SHINE = { "Bus Fabric": 8, "BMD Car Fabric": 8, Velvet: 8, "Turkish Print Suede": 14 };
const patterned = (f) => ["Bus Fabric", "BMD Car Fabric", "Embroidered Leatherette", "Turkish Print Suede"].includes(f.range) || /perforated|punch|quilted/i.test(f.title);

const DESIGNS = { solid: "Solid Classic", diamond: "Diamond Quilted", dual: "Dual-Tone Sport", perforated: "Perforated Leather", ribbed: "Horizontal Ribbed" };
const TEXTURES = { plain: "Plain", barfi: "Barfi", leaf: "Leaf", chain: "Chain" };
const PRESETS = {
  "All-Black Stealth": { design: "ribbed", seat: "Mayur Turkish Leather/Black", side: "Mayur Turkish Leather/Black Perforated", accent: "#6c737a", roof: "Auto Roof Fabric/Black", floor: "Matting/Black Barfi" },
  "Executive Tan": { design: "diamond", seat: "Mayur Nappa 2.0/3", side: "Mayur Nappa 2.0/4", accent: "#ebe4d5", roof: "Auto Roof Fabric/Light Beige", floor: "Matting/Coffee Barfi" },
  "Cream & Coffee": { design: "dual", seat: "Mayur Nappa 2.0/4", side: "Mayur Nappa 2.0/11", accent: "#3e2c24", roof: "Auto Roof Fabric/Beige", floor: "Matting/Coffee Leaf" },
  "Ruby Sport": { design: "dual", seat: "Mayur Sakka Pro 0.9/M-2", side: "Mayur Sakka Pro 0.9/M-3", accent: "#cdb898", roof: "Auto Roof Fabric/Black", floor: "Matting/Black Leaf" },
};
const DEFAULT = { car: "Hyundai Creta", texture: "barfi", ...PRESETS["Executive Tan"] };
const STORE = "rohan-car-studio";

const $ = (id) => document.getElementById(id);
const isHex = (value) => /^#[0-9a-f]{6}$/i.test(value);
const nameOf = (value) => BY_ID[value]?.title || (COLOURS.find(([, c]) => c === value) || ["Custom colour"])[0];
const hexOf = (value) => BY_ID[value]?.hex || value;
const isCloth = (part) => (v) => isHex(v) || (Object.hasOwn(BY_ID, v) && rangesFor(part).includes(BY_ID[v].range));
const WEB = $("fabrics").dataset.base;
// What cabin.js needs to draw a choice.
function cloth(value) {
  const f = BY_ID[value];
  return f ? { hex: f.hex, tile: `${WEB}tiles/${f.file}`, repeat: f.repeat, size: SIZE[f.range] || 260, shine: SHINE[f.range] ?? 40 } : { hex: value, shine: 46 };
}
const findCar = (full) => {
  for (const [brand, models] of Object.entries(CARS)) {
    for (const [model, body, kind] of models) if (`${brand} ${model}` === full) return { full, body, kind };
  }
  return null;
};

// A saved look may come from an older version of this page: keep only what
// is still valid and use the default for the rest.
function load() {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(STORE)) || {}; } catch { /* blocked or damaged: start fresh */ }
  const ok = {
    car: (v) => findCar(v), design: (v) => Object.hasOwn(DESIGNS, v), texture: (v) => Object.hasOwn(TEXTURES, v),
    seat: isCloth("seat"), side: isCloth("side"), accent: isHex, roof: isCloth("roof"), floor: isCloth("floor"),
  };
  return Object.fromEntries(Object.keys(DEFAULT).map((key) => [key, ok[key](saved[key]) ? saved[key] : DEFAULT[key]]));
}

const state = load();
const cabin = createCabin($("cabin"), { base: $("cabin").dataset.base, onZone: showZone });
let body = null, space = null; // space: the 3D cabin, loaded the first time it is needed

// Shows the 3D cabin for cars that have one. The photo stays until it is ready,
// and for good if this phone or browser cannot draw it.
function show3D(car) {
  const model = MODELS_3D[car.full], box = $("cabin3d");
  const live = (on) => { box.dataset.on = String(on); $("views").hidden = !on; if ($("hint")) $("hint").hidden = !on; $("cabin").inert = on; note(on); };
  if (!model) { $("loading").hidden = true; return live(false); }
  if (!space) {
    space = { ready: false, failed: false };
    const fail = () => { Object.assign(space, { ready: false, failed: true }); $("loading").hidden = true; live(false); };
    const script = document.createElement("script");
    script.src = box.dataset.viewer;
    script.onerror = fail;
    script.onload = () => {
      try {
        space.cabin = createCabin3D(box, { url: box.dataset.base + model + box.dataset.version, grain: box.dataset.base + "grain.webp", onZone: showZone, onFail: fail,
          onReady() { space.ready = true; $("loading").hidden = true; draw(); } });
        draw();
      } catch { fail(); } // no WebGL
    };
    document.head.append(script);
  }
  $("loading").hidden = space.ready || space.failed;
  live(space.ready);
}
function note(is3D) {
  $("note").textContent = (is3D ? "This is a Creta-size 3D cabin, not an exact copy of the car. " : "The picture shows a typical cabin for this type of car, not the exact model. ")
    + "Screens change colours a little, so please check a real sample before you order.";
}

function choose(change) {
  Object.assign(state, change);
  try { localStorage.setItem(STORE, JSON.stringify(state)); } catch { /* private mode: still works, just not saved */ }
  draw();
}

function draw() {
  const car = findCar(state.car), dual = state.design === "dual", seat = BY_ID[state.seat];
  if (car.body !== body) { body = car.body; cabin.setBody(body); }
  const { design } = state, texture = BY_ID[state.floor] ? "plain" : state.texture; // mat photos show their own texture
  cabin.update({ design, texture, accent: state.accent, seat: cloth(state.seat), side: cloth(state.side), roof: cloth(state.roof), floor: cloth(state.floor) });
  show3D(car);
  const words = `${car.full} cabin with ${nameOf(state.seat)} seats in ${DESIGNS[state.design]}, ${nameOf(state.roof)} roof and ${nameOf(state.floor)} mats`;
  cabin.describe(words);
  if (space?.cabin) { space.cabin.update({ design, texture: state.texture, seat: hexOf(state.seat), accent: dual ? hexOf(state.side) : state.accent, roof: hexOf(state.roof), floor: hexOf(state.floor) }); space.cabin.describe(`3D ${words}. Drag or use the arrow keys to look around.`); }

  $("car").value = state.car;
  $("car-name").textContent = car.full;
  $("car-kind").textContent = car.kind;
  document.querySelector("[data-part=accent]").hidden = dual;
  document.querySelector("[data-part=side]").hidden = !dual;
  $("texture-group").hidden = Boolean(BY_ID[state.floor]);
  $("own-pattern").hidden = !(seat && patterned(seat));
  document.querySelectorAll("[data-design]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.design === state.design)));
  document.querySelectorAll("[data-texture]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.texture === state.texture)));
  document.querySelectorAll("[data-preset]").forEach((b) => {
    const match = Object.entries(PRESETS[b.dataset.preset]).every(([key, value]) => state[key] === value);
    b.setAttribute("aria-pressed", String(match));
  });
  document.querySelectorAll(".colours").forEach((box) => {
    const value = state[box.dataset.part], hex = hexOf(value);
    box.querySelectorAll("[data-hex], [data-fabric]").forEach((b) => b.setAttribute("aria-pressed", String((b.dataset.fabric || b.dataset.hex) === value)));
    box.querySelector(".chosen").textContent = nameOf(value);
    box.querySelector("[type=color]").value = hex;
    const text = box.querySelector("[type=text]");
    if (document.activeElement !== text) { text.value = BY_ID[value] ? "" : hex.toUpperCase(); text.removeAttribute("aria-invalid"); }
  });

  const rows = [
    ["Car", car.full], ["Seat design", DESIGNS[design]],
    ["Seats", nameOf(state.seat), state.seat],
    dual ? ["Side panels", nameOf(state.side), state.side] : ["Stitching", nameOf(state.accent), state.accent],
    ["Roof", nameOf(state.roof), state.roof],
    ["Floor mats", nameOf(state.floor) + (BY_ID[state.floor] ? "" : `, ${TEXTURES[state.texture]}`), state.floor],
  ];
  $("summary").replaceChildren(...rows.map(([label, name, value]) => {
    const row = document.createElement("div"), dt = document.createElement("dt"), dd = document.createElement("dd"), f = BY_ID[value];
    dt.textContent = label;
    dd.textContent = name;
    if (value) {
      const dot = document.createElement("i"), more = document.createElement(f ? "a" : "span");
      dot.style.background = f ? `url("${WEB}shades/${f.file}") center / cover` : value;
      if (f) { dot.className = "photo"; more.href = `/view/${f.slug}#page-${f.page}`; }
      more.textContent = f ? f.range : value.toUpperCase();
      dd.prepend(dot);
      dd.append(more);
    }
    row.append(dt, dd);
    return row;
  }));
}

// Choosing a fabric that has its own pattern turns off stitched patterns, so
// that the two do not fight. The visitor can still turn one back on.
function pick(part, f) {
  choose({ [part]: f.id, ...(part === "seat" && patterned(f) && !["solid", "dual"].includes(state.design) ? { design: "solid" } : {}) });
}

// The fabrics of one range, as photos.
function showRange(box, range) {
  const part = box.dataset.part;
  box.querySelector("select").value = range;
  box.querySelector(".fabrics").replaceChildren(...FABRICS.filter((f) => f.range === range).map((f) => {
    const b = button("fabric", "fabric", f.id, f.title), photo = new Image();
    Object.assign(photo, { loading: "lazy", width: 300, height: 300, alt: "", src: `${WEB}shades/${f.file}` });
    b.prepend(photo);
    b.setAttribute("aria-pressed", String(state[part] === f.id));
    b.addEventListener("click", () => pick(part, f));
    return b;
  }));
}
// Opens every list at the range of the fabric in use.
function showRanges() {
  document.querySelectorAll(".colours[data-cloth]").forEach((box) => showRange(box, BY_ID[state[box.dataset.part]]?.range || rangesFor(box.dataset.part)[0]));
}

function showZone(zone) {
  document.querySelectorAll("[role=tab]").forEach((tab) => {
    const on = tab.dataset.zone === zone;
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
    $(tab.getAttribute("aria-controls")).hidden = !on;
  });
}

// Build the controls from the lists above.
for (const [brand, models] of Object.entries(CARS)) {
  const group = document.createElement("optgroup");
  group.label = brand;
  group.append(...models.map(([model]) => new Option(model, `${brand} ${model}`)));
  $("car").append(group);
}
$("car").addEventListener("change", (event) => choose({ car: event.target.value }));

function button(className, key, value, label, style = {}) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = className;
  b.dataset[key] = value;
  b.textContent = label;
  for (const [name, v] of Object.entries(style)) b.style.setProperty(name, v);
  return b;
}

$("presets").append(...Object.entries(PRESETS).map(([name, look]) => {
  const b = button("preset", "preset", name, name);
  const strip = document.createElement("i");
  for (const part of ["roof", "seat", look.design === "dual" ? "side" : "seat", "floor"]) {
    const piece = document.createElement("u");
    piece.style.backgroundImage = `url("${WEB}shades/${BY_ID[look[part]].file}")`;
    strip.append(piece);
  }
  b.prepend(strip);
  b.addEventListener("click", () => { choose(look); showRanges(); });
  return b;
}));

$("designs").append(...Object.entries(DESIGNS).map(([key, name]) => {
  const b = button("design", "design", key, name);
  const sample = document.createElement("i");
  sample.className = `sample ${key}`;
  b.prepend(sample);
  b.addEventListener("click", () => choose({ design: key }));
  return b;
}));

$("textures").append(...Object.entries(TEXTURES).map(([key, name]) => {
  const b = button("chip", "texture", key, name);
  b.addEventListener("click", () => choose({ texture: key }));
  return b;
}));

document.querySelectorAll(".colours").forEach((box) => {
  const part = box.dataset.part;
  box.querySelector(".swatches")?.append(...COLOURS.map(([name, hex]) => {
    const b = button("swatch", "hex", hex, "", { "--c": hex });
    b.title = name;
    b.setAttribute("aria-label", name);
    b.addEventListener("click", () => choose({ [part]: hex }));
    return b;
  }));
  if (box.dataset.cloth) {
    const select = box.querySelector("select"), ranges = rangesFor(part);
    select.append(...ranges.map((range) => new Option(`${range} (${FABRICS.filter((f) => f.range === range).length})`, range)));
    select.closest(".pick-range").hidden = ranges.length < 2;
    select.addEventListener("change", () => showRange(box, select.value));
  }
  const text = box.querySelector("[type=text]");
  box.querySelector("[type=color]").addEventListener("input", (event) => choose({ [part]: event.target.value }));
  text.addEventListener("input", () => {
    const hex = `#${text.value.trim().replace(/^#/, "")}`.toLowerCase();
    if (isHex(hex)) { text.removeAttribute("aria-invalid"); choose({ [part]: hex }); }
    else text.setAttribute("aria-invalid", "true");
  });
  text.addEventListener("blur", draw);
});

function look(view) {
  space?.cabin?.setView(view);
  document.querySelectorAll("[data-view]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === view)));
}
$("cabin3d").addEventListener("pointerdown", () => $("hint").remove(), { once: true });
$("views").append(...Object.entries(VIEWS).map(([key, name]) => {
  const b = button("", "view", key, name);
  b.setAttribute("aria-pressed", String(key === "front"));
  b.addEventListener("click", () => look(key));
  return b;
}));

const tabs = [...document.querySelectorAll("[role=tab]")];
tabs.forEach((tab, n) => {
  tab.addEventListener("click", () => { showZone(tab.dataset.zone); look(ZONE_VIEW[tab.dataset.zone]); });
  tab.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = tabs[(n + step + tabs.length) % tabs.length];
    showZone(next.dataset.zone);
    look(ZONE_VIEW[next.dataset.zone]);
    next.focus();
  });
});

$("reset").addEventListener("click", () => { choose(DEFAULT); showRanges(); showZone("seats"); look("front"); });

showZone("seats");
showRanges();
draw();
