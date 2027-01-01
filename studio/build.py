"""Split the keyed cabin photos into the layers the Car Studio recolours.

Each photo in studio/photos has green seats, a blue roof and magenta mats.
For every photo this writes, into static/studio/cabins:
  <name>.webp       the photo in neutral greys (its light, folds and shine)
  <name>-mask.webp  which pixels are seat (red), roof (green) and mat (blue)
and cabins.json with the seam lines and the normal brightness of each zone.

Run:  .venv/bin/python studio/build.py
"""
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageFilter

HERE = Path(__file__).parent
OUT = HERE.parent / "static/studio/cabins"
W, H = 1600, 1206


def ramp(value, low, high):
    return 0.0 if value <= low else 1.0 if value >= high else (value - low) / (high - low)


def split(name):
    photo = Image.open(HERE / "photos" / f"{name}.jpg").convert("RGB").resize((W, H), Image.LANCZOS)
    grey, mask, levels = [], [], ([], [], [])
    for i, (r, g, b) in enumerate(photo.getdata()):
        top = max(r, g, b) or 1
        seat = ramp((g - max(r, b)) / top, .07, .17)
        roof = ramp((b - r) / top, .42, .68) if b >= g else 0.0
        mat = ramp((min(r, b * 1.25) - g) / top, .16, .38)
        light = .3 * r + .59 * g + .11 * b
        zone = max(seat, roof, mat)
        value = light + (top - light) * zone
        if zone > .97 and i % 7 == 0:
            levels[(seat, roof, mat).index(zone)].append(top)
        red = ramp((r - max(g, b)) / top, .5, .8) * (1 - mat)
        y = i // W / H
        if zone < .05 and light > 225 and max(r, g, b) - min(r, g, b) < 60:
            # Plain white windows become a soft, out-of-focus daylight.
            k = ramp(light, 225, 250)
            sky = (214 - 50 * y, 226 - 45 * y, 236 - 50 * y)
            grey.append(tuple(int(value + (c - value) * k) for c in sky))
        else:
            grey.append((int(value + (r - value) * red), int(value + (g - value) * red), int(value + (b - value) * red)))
        mask.append(tuple(int(round(z * 15)) * 17 for z in (seat, roof, mat)))
    base = Image.new("RGB", (W, H))
    base.putdata(grey)
    masks = Image.new("RGB", (W, H))
    masks.putdata(mask)
    masks = masks.filter(ImageFilter.MedianFilter(3))
    base.save(OUT / f"{name}.webp", quality=88, method=6)
    masks.save(OUT / f"{name}-mask.webp", lossless=True, method=6)
    return name, [sorted(z)[len(z) * 4 // 5] for z in levels]


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    seams = json.loads((HERE / "seams.json").read_text())
    with ProcessPoolExecutor(5) as pool:
        for name, level in pool.map(split, seams):
            seams[name]["level"] = level
            print(name, level)
    (OUT / "cabins.json").write_text(json.dumps(seams, separators=(",", ":")))
