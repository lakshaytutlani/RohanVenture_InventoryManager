// Car Studio page: choices, saved state and summary. cabin.js does the drawing.

// body is a key of BODIES in cabin.js. To add a car, add a line here.
const CARS = {
  Hyundai: [["Creta", "suv", "SUV, 5 seats"], ["Venue", "compact", "Compact SUV, 5 seats"], ["Verna", "sedan", "Sedan, 5 seats"]],
  "Maruti Suzuki": [["Swift", "hatchback", "Hatchback, 5 seats"], ["Brezza", "compact", "Compact SUV, 5 seats"], ["Grand Vitara", "suv", "SUV, 5 seats"]],
  "Tata Motors": [["Nexon", "compact", "Compact SUV, 5 seats"], ["Harrier", "suv", "SUV, 5 seats"], ["Punch", "hatchback", "Micro SUV, 5 seats"]],
  Mahindra: [["XUV700", "suv7", "SUV, up to 7 seats"], ["Scorpio-N", "suv7", "SUV, up to 7 seats"], ["Thar", "offroad", "Off-roader, 4 seats"]],
};

const COLOURS = [
  ["Charcoal Black", "#1f1f22"], ["Slate Grey", "#6c737a"], ["Light Grey", "#c4c3be"], ["Ivory", "#ebe4d5"],
  ["Beige", "#cdb898"], ["Tan Cognac", "#a9683b"], ["Saddle Brown", "#7a4a2b"], ["Espresso", "#3e2c24"],
  ["Wine Red", "#6e1f2b"], ["Cherry Red", "#b3202c"], ["Olive Green", "#5c6142"], ["Navy Blue", "#26344f"],
];
const DESIGNS = { solid: "Solid Classic", diamond: "Diamond Quilted", dual: "Dual-Tone Sport", perforated: "Perforated Leather", ribbed: "Horizontal Ribbed" };
const TEXTURES = { plain: "Plain", barfi: "Barfi", leaf: "Leaf", chain: "Chain" };
const PRESETS = {
  "All-Black Stealth": { design: "perforated", seat: "#1f1f22", accent: "#6c737a", roof: "#1f1f22", floor: "#1f1f22", texture: "barfi" },
  "Executive Tan": { design: "diamond", seat: "#a9683b", accent: "#ebe4d5", roof: "#ebe4d5", floor: "#3e2c24", texture: "barfi" },
  "Cream & Espresso": { design: "dual", seat: "#ebe4d5", accent: "#3e2c24", roof: "#cdb898", floor: "#3e2c24", texture: "chain" },
  "Wine Red Sport": { design: "ribbed", seat: "#6e1f2b", accent: "#cdb898", roof: "#1f1f22", floor: "#1f1f22", texture: "leaf" },
};
const DEFAULT = { car: "Hyundai Creta", ...PRESETS["Executive Tan"] };
const STORE = "rohan-car-studio";

const $ = (id) => document.getElementById(id);
const isHex = (value) => /^#[0-9a-f]{6}$/i.test(value);
const nameOf = (hex) => (COLOURS.find(([, c]) => c === hex) || ["Custom colour"])[0];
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
    seat: isHex, accent: isHex, roof: isHex, floor: isHex,
  };
  return Object.fromEntries(Object.keys(DEFAULT).map((key) => [key, ok[key](saved[key]) ? saved[key] : DEFAULT[key]]));
}

const state = load();
const cabin = createCabin($("cabin"), { base: $("cabin").dataset.base, onZone: showZone });
let body = null;

function choose(change) {
  Object.assign(state, change);
  try { localStorage.setItem(STORE, JSON.stringify(state)); } catch { /* private mode: still works, just not saved */ }
  draw();
}

function draw() {
  const car = findCar(state.car), accentName = state.design === "dual" ? "Side colour" : "Stitching";
  if (car.body !== body) { body = car.body; cabin.setBody(body); }
  cabin.update(state);
  cabin.describe(`${car.full} cabin with ${nameOf(state.seat)} seats in ${DESIGNS[state.design]}, ${nameOf(state.roof)} roof and ${nameOf(state.floor)} mats`);

  $("car").value = state.car;
  $("car-name").textContent = car.full;
  $("car-kind").textContent = car.kind;
  $("accent-title").textContent = accentName;
  document.querySelectorAll("[data-design]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.design === state.design)));
  document.querySelectorAll("[data-texture]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.texture === state.texture)));
  document.querySelectorAll("[data-preset]").forEach((b) => {
    const match = Object.entries(PRESETS[b.dataset.preset]).every(([key, value]) => state[key] === value);
    b.setAttribute("aria-pressed", String(match));
  });
  document.querySelectorAll(".colours").forEach((box) => {
    const hex = state[box.dataset.part];
    box.querySelectorAll("[data-hex]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.hex === hex)));
    box.querySelector(".chosen").textContent = nameOf(hex);
    box.querySelector("[type=color]").value = hex;
    const text = box.querySelector("[type=text]");
    if (document.activeElement !== text) { text.value = hex.toUpperCase(); text.removeAttribute("aria-invalid"); }
  });

  const rows = [
    ["Car", car.full], ["Seat design", DESIGNS[state.design]],
    ["Seats", nameOf(state.seat), state.seat], [accentName, nameOf(state.accent), state.accent],
    ["Roof", nameOf(state.roof), state.roof], ["Floor mats", `${nameOf(state.floor)}, ${TEXTURES[state.texture]}`, state.floor],
  ];
  $("summary").replaceChildren(...rows.map(([label, value, hex]) => {
    const row = document.createElement("div"), dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = label;
    dd.textContent = value;
    if (hex) {
      const dot = document.createElement("i"), code = document.createElement("span");
      dot.style.background = hex;
      code.textContent = hex.toUpperCase();
      dd.prepend(dot);
      dd.append(code);
    }
    row.append(dt, dd);
    return row;
  }));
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
  strip.style.background = `linear-gradient(90deg, ${look.roof} 25%, ${look.seat} 25% 62%, ${look.accent} 62% 75%, ${look.floor} 75%)`;
  b.prepend(strip);
  b.addEventListener("click", () => choose(look));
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
  box.querySelector(".swatches").append(...COLOURS.map(([name, hex]) => {
    const b = button("swatch", "hex", hex, "", { "--c": hex });
    b.title = name;
    b.setAttribute("aria-label", name);
    b.addEventListener("click", () => choose({ [part]: hex }));
    return b;
  }));
  const text = box.querySelector("[type=text]");
  box.querySelector("[type=color]").addEventListener("input", (event) => choose({ [part]: event.target.value }));
  text.addEventListener("input", () => {
    const hex = `#${text.value.trim().replace(/^#/, "")}`.toLowerCase();
    if (isHex(hex)) { text.removeAttribute("aria-invalid"); choose({ [part]: hex }); }
    else text.setAttribute("aria-invalid", "true");
  });
  text.addEventListener("blur", draw);
});

const tabs = [...document.querySelectorAll("[role=tab]")];
tabs.forEach((tab, n) => {
  tab.addEventListener("click", () => showZone(tab.dataset.zone));
  tab.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = tabs[(n + step + tabs.length) % tabs.length];
    showZone(next.dataset.zone);
    next.focus();
  });
});

$("reset").addEventListener("click", () => { choose(DEFAULT); showZone("seats"); });

showZone("seats");
draw();
