"""Correct the colour of the sample photos.

Reads the untouched photos in photos-original/ and writes corrected ones with
the same names to photos/. It evens out glare and shadow, removes the green
tint of the phone camera and moves each shade towards the colour in its name,
keeping the real grain. Only photos listed in photos-original/ are touched, so
a new, well-lit photo saved straight into photos/ is used exactly as it is.

Run: .venv/bin/python catalogues/colours.py
"""

import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageFilter, ImageMath, ImageOps, ImageStat

HERE = Path(__file__).resolve().parent
SOURCE, OUT = HERE / "photos-original", HERE / "photos"

# Colour word -> (colour, how far to move towards it: 0 = leave, 1 = all the way).
# The first match wins. Names that are not colours ("Dzire", "Xylo") are not
# listed: those only get even light and a neutral balance.
NAMES = [
    (r"^(velvet )?black", (31, 31, 33), .94),
    (r"^dark coffee", (52, 38, 32), .8), (r"^light coffee", (116, 86, 69), .65), (r"^coffee", (68, 48, 39), .8),
    (r"^dark tan", (146, 80, 50), .55), (r"^tan", (170, 94, 56), .65),
    (r"^rust brown", (142, 74, 50), .6), (r"^brown", (132, 80, 52), .6),
    (r"^light camel", (186, 158, 112), .5), (r"^camel beige", (176, 148, 122), .5), (r"^camel", (198, 148, 92), .6),
    (r"^dark beige", (156, 130, 104), .5), (r"^(light )?beige", (200, 184, 158), .6),
    (r"^light cream", (224, 211, 189), .65), (r"^cream", (222, 207, 176), .65), (r"^creta ivory", (222, 214, 197), .5), (r"^ivory", (226, 217, 198), .65), (r"^white", (236, 234, 228), .8),
    (r"^ruby", (140, 27, 38), .65), (r"^red", (190, 22, 32), .6), (r"^(xuv )?cherry", (132, 26, 40), .65),
    (r"^potato pink", (182, 160, 150), .45), (r"^pink", (214, 160, 166), .5),
    (r"^dark grey", (72, 75, 80), .6), (r"^ash grey", (164, 164, 161), .6), (r"^light grey", (178, 179, 179), .5), (r"^grey", (122, 124, 127), .5),
    (r"^dark blue", (34, 46, 74), .6),
]
# Single shades where the name alone would mislead.
SPECIAL = {
    ("Mayur 0.8", "M-8"): ((128, 131, 133), .6),
    ("Mayur 0.8", "M-9"): ((72, 76, 82), .4),
    ("Embroidered Leatherette", "Design 10"): ((214, 209, 200), .5),
}
# Used exactly as photographed: whole ranges, or single shades.
KEEP = {"Stanley", ("Mayur Nappa 2.0", "8"), ("Polynova Sakka", "N-13"), ("Polynova Sherpa", "Light Coffee")}
# Only the light is evened out; the colour stays as photographed.
AS_SHOT = {"Smooth Leather", "Phoenix"}
# Part of the photo to use (left, top, right, bottom), to leave out shadows and
# whatever else is in the picture.
CROP = {("Smooth Leather", code): box for code, box in {
    "1": (.02, .2, .98, .97), "2": (.05, .18, .98, .98), "3": (.02, .05, .98, .97), "3P": (.02, .03, .98, .98),
    "4": (.03, .04, .98, .98), "6": (.02, .1, .98, .98), "7": (.02, .02, .98, .96), "8": (.1, .02, .95, .98),
    "9": (.28, .02, .95, .98), "10": (.02, .06, .98, .96), "11": (.02, .07, .98, .9), "12": (.02, .05, .98, .9),
    "13": (.02, .02, .95, .98), "16": (.08, .02, .95, .96), "17": (.02, .05, .96, .98), "18": (.1, .02, .96, .9),
    "19": (.02, .02, .8, .9)}.items()}
CROP.update({("Phoenix", code): box for code, box in {
    "1": (.02, .1, .53, .95), "2": (.02, .03, .9, .95), "6": (.02, .28, .98, .98), "9": (.2, .08, .95, .76),
    "10": (.02, .18, .98, .98), "11": (.02, .15, .98, .94), "13": (.05, .05, .9, .95), "15": (.38, .1, .98, .95),
    "16": (.02, .03, .95, .96), "17": (.02, .05, .7, .98), "20": (.03, .2, .95, .95)}.items()})
CROP.update({("Auto Roof Fabric", code): box for code, box in {
    "1": (.02, .12, .96, .95), "2": (.03, .2, .97, .9), "3": (.03, .2, .97, .9), "4": (.03, .1, .97, .86),
    "5": (.12, .12, .97, .78), "6": (.03, .14, .97, .86), "7": (.03, .05, .97, .84), "8": (.02, .03, .97, .76),
    "9": (.03, .06, .97, .7), "10": (.03, .04, .97, .7)}.items()})
# Roof fabric: photos without a sharp knit, the photo to take it from, and how
# much more of a photo to show when it was taken from closer.
BLURRED, SHARP, KNIT = {"5", "6", "8", "9", "10"}, "3", {"7": 1.45}
# Where a shiny material shows its real colour: the part of the photo with the
# least shop light on it. Shades not listed use the middle of the photo.
SHADE = {("Phoenix", code): box for code, box in {
    "1": (.05, .75, .5, .92), "2": (.05, .55, .8, .85), "3": (.1, .6, .9, .92), "5": (.1, .78, .9, .93), "8": (.3, .6, .9, .9),
    "9": (.25, .68, .8, .84), "10": (.1, .5, .9, .9), "12": (.1, .55, .9, .85), "13": (.2, .8, .8, .93),
    "15": (.05, .78, .3, .93), "17": (.1, .5, .65, .85), "18": (.1, .4, .9, .9), "19": (.1, .7, .6, .93), "20": (.15, .74, .8, .9)}.items()}
# Blacks that the shop light turned grey all over, so no part shows the real colour.
BLACK = {("Smooth Leather", "19")}
PATTERNED = {"Embroidered Leatherette", "BMD Car Fabric", "Bus Fabric", "Velvet", "Turkish Print Suede"}


def average(image):
    return ImageStat.Stat(image).mean


def neutral(rgb):
    """Take out the green tint and give weak colours a little more life."""
    r, g, b = rgb
    if g >= r and g >= b and max(rgb) - min(rgb) < 30:  # a tint, not a green material
        g = (r + b) / 2
    grey = (r + g + b) / 3
    return tuple(max(0, min(255, grey + (v - grey) * 1.18)) for v in (r, g, b))


def woven(photo, code):
    """Roof lining: a clean piece of the knit in the shade of this photo. Photos
    in BLURRED are out of focus or full of lint, so they borrow the knit of a
    sharp one: it is the same material in another colour."""
    rgb = ImageStat.Stat(photo).median
    if max(rgb) < 70 and max(rgb) - min(rgb) < 10:
        rgb = [sum(rgb) / 3 * .72] * 3  # a black, lightened by the shop light
    if code in BLURRED:
        source = next((SOURCE / "13 Auto Roof Fabric").glob(f"* {SHARP} - *"))
        with Image.open(source) as image:
            photo = ImageOps.exif_transpose(image).convert("RGB")
        code = SHARP
    w, h = photo.size
    zoom = KNIT.get(code, 1)
    cut = (round(520 * zoom), round(640 * zoom))
    photo = photo.crop(((w - cut[0]) // 2, (h - cut[1]) // 2, (w + cut[0]) // 2, (h + cut[1]) // 2)).resize((1040, 1280), Image.LANCZOS)
    light = photo.convert("L")
    base = flat_factor(light, 60, 1).convert("F")
    return Image.merge("RGB", [ImageMath.eval(
        "convert(min(max(v + (d / (b + 1.0) - 1) * g, 0), 255), 'L')", d=light.convert("F"), b=base, v=float(v), g=float(14 + v * .5))
        for v in rgb])


def target(title, code, name, now):
    if (title, code) in SPECIAL:
        rule = SPECIAL[title, code]
    else:
        rule = next(((rgb, weight) for words, rgb, weight in NAMES if re.search(words, (name or code).lower())), None)
    now = neutral(now)
    return now if rule is None else tuple(a + (b - a) * rule[1] for a, b in zip(now, rule[0]))


def flat_factor(light, radius, strength):
    """Brightness of the photo's own lighting, to divide out."""
    w, h = light.size
    small = light.resize((max(1, w // 4), max(1, h // 4)), Image.BOX)
    pad = round(radius / 4 * 2)
    small = ImageOps.expand(small, pad, 0)
    # Repeat the edge instead of black, so the borders are not brightened.
    inner = light.resize((w // 4, h // 4), Image.BOX)
    iw, ih = inner.size
    small.paste(inner.crop((0, 0, 1, ih)).resize((pad, ih)), (0, pad))
    small.paste(inner.crop((iw - 1, 0, iw, ih)).resize((pad, ih)), (pad + iw, pad))
    band = small.crop((0, pad, small.width, pad + 1)).resize((small.width, pad))
    small.paste(band, (0, 0))
    band = small.crop((0, pad + ih - 1, small.width, pad + ih)).resize((small.width, pad))
    small.paste(band, (0, pad + ih))
    return small.filter(ImageFilter.GaussianBlur(radius / 4)).crop((pad, pad, pad + iw, pad + ih)).resize((w, h), Image.BICUBIC)


def plain(photo, rgb):
    """One-colour material: keep only the grain and give it the right colour."""
    light = photo.convert("L")
    base = flat_factor(light, min(photo.size) * .09, 1)
    bright = sum(rgb) / 3
    sheen = 10 + bright * .05
    # Grain on dark material is mostly glare, so calm it a little.
    grain = .8 if bright < 60 else 1.0
    channels = []
    for value in rgb:
        channels.append(ImageMath.eval(
            "convert(min(max(v * (1 + (d / (b + 1.0) - 1) * g) + s * (d / (b + 1.0) - 1), 0), 255), 'L')",
            d=light.convert("F"), b=base.convert("F"), v=float(value), g=grain, s=float(sheen)))
    return Image.merge("RGB", channels)


def patterned(photo, title, code, name):
    """Stitched or printed material: correct the whole photo, keep its colours."""
    if title == "Bus Fabric":
        if name.lower().startswith(("red", "bright red")) and average(photo)[2] > 50:
            # The camera turned these reds pink; greys and yellows stay put.
            photo = photo.convert("RGB", (.9, .1, 0, 0, 0, 1, 0, 0, -.16, .16, 1, 0))
        return photo
    if title == "Turkish Print Suede":
        return photo
    light = photo.convert("L")
    base = flat_factor(light, min(photo.size) * .3, 1).convert("F")
    now = average(photo)
    middle = average(light)[0]
    want = neutral(now)
    if title == "Embroidered Leatherette" and "," not in name:
        want = target(title, code, name, now)
    elif name.lower().startswith("black"):
        want = (want[0] * .82, want[1] * .78, want[2] * .82) if middle > 40 else want
    gain = [min(1.6, a / max(b, 1)) for a, b in zip(want, now)]
    return Image.merge("RGB", [
        ImageMath.eval("convert(min(max(c * k * (m / (b + 1.0)), 0), 255), 'L')", c=c.convert("F"), b=base, m=float(middle), k=float(k))
        for c, k in zip(photo.split(), gain)])


def correct(path):
    title = re.sub(r"^\d+\s+", "", path.parent.name)
    code, _, name = re.sub(r"^\d+\s+", "", path.stem).partition(" - ")
    out = OUT / path.parent.name / path.name
    if not out.exists():
        return f"{path.parent.name}/{path.name}: no longer in photos/, skipped"
    if title in KEEP or (title, code) in KEEP:
        out.write_bytes(path.read_bytes())
        return None
    with Image.open(path) as image:
        photo = ImageOps.exif_transpose(image).convert("RGB")
    shade = average(photo.crop([round(v * side) for v, side in zip(SHADE.get((title, code), (.2, .2, .8, .8)), photo.size * 2)]))
    if (title, code) in CROP:
        photo = photo.crop([round(v * side) for v, side in zip(CROP[title, code], photo.size * 2)])
    if min(photo.size) < 700:
        k = 700 / min(photo.size)
        photo = photo.resize((round(photo.width * k), round(photo.height * k)), Image.LANCZOS)
    if title in PATTERNED and not (title == "Velvet" and name.endswith("Plain")) and not (title == "BMD Car Fabric" and name in ("Khaki Plain", "Charcoal Plain")):
        result = patterned(photo, title, code, name)
    elif title == "Auto Roof Fabric":
        return woven(photo, code).save(out, quality=92)
    elif title in AS_SHOT:
        if (title, code) not in SHADE:
            w, h = photo.size
            shade = average(photo.crop((w // 5, h // 5, w * 4 // 5, h * 4 // 5)))
        if (title, code) in BLACK:
            shade = (33, 33, 35)
        if max(shade) < 70 and max(shade) - min(shade) < 10:  # a black with the camera's tint
            shade = [sum(shade) / 3] * 3
        result = plain(photo, shade)
    elif title in ("Velvet", "BMD Car Fabric"):
        result = plain(photo, neutral(average(photo)))
    else:
        result = plain(photo, target(title, code, name, average(photo)))
    result.filter(ImageFilter.UnsharpMask(1.6, 45, 2)).save(out, quality=92)


if __name__ == "__main__":
    photos = sorted(p for p in SOURCE.glob("*/*") if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    with ProcessPoolExecutor(4) as pool:
        notes = [n for n in pool.map(correct, photos) if n]
    print(f"{len(photos) - len(notes)} photos written", *notes, sep="\n")
    sys.exit(0)
