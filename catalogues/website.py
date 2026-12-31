"""Pictures and shade list for the public web page, made from the same photos
as the catalogues. Called by build.py; writes into static/catalogues/web/."""

import colorsys
import re

from PIL import Image

import cover_art
from cover_art import _place, _stand, armchair, bus_seat, car_seat, mat, quilted_bag, rolls, scene, tote

# Colour families for the shade finder. The label decides when it names a
# colour; labels such as "Dzire" or "Xylo" are sorted by the photo itself.
FAMILIES = ["Black", "Grey", "Cream and beige", "Tan and brown", "Red and pink", "Blue", "Yellow, orange and green"]
WORDS = [
    (r"black", "Black"),
    (r"potato pink|dusty pink|beige|cream|ivory|white|camel beige", "Cream and beige"),
    (r"charcoal|gr[ea]y|slaty|silver|mouse", "Grey"),
    (r"^red|cherry|ruby|maroon|pink|bright red|\bred$", "Red and pink"),
    (r"^(royal |dark )?blue", "Blue"),
    (r"yellow|orange|^green", "Yellow, orange and green"),
    (r"tan|coffee|brown|camel|khaki|rust|golden", "Tan and brown"),
]


def _average(path):
    with Image.open(path) as photo:
        w, h = photo.size
        return photo.convert("RGB").crop((w // 5, h // 5, w * 4 // 5, h * 4 // 5)).resize((1, 1), Image.BOX).getpixel((0, 0))


def _family(label, rgb):
    label = label.lower().split(",")[0]  # "Blue, Red" is mainly blue
    for words, family in WORDS:
        if re.search(words, label):
            return family
    hue, light, _ = colorsys.rgb_to_hls(*(v / 255 for v in rgb))
    vivid = (max(rgb) - min(rgb)) / 255
    if light < .2:
        return "Black"
    if light < .3 and rgb[0] > rgb[2] + 8:
        return "Tan and brown"
    if vivid < .07:
        return "Cream and beige" if light > .62 else "Grey"
    if hue < .03 or hue > .9:
        return "Red and pink" if vivid > .15 and hue > .8 or vivid > .3 else "Tan and brown"
    if .5 < hue < .72:
        return "Blue"
    return "Cream and beige" if light > .49 and vivid < .25 else "Tan and brown"


def shades(ranges, manifest, pages_of, path_of, out):
    """Save a small square of every photo and return the list for the page."""
    out.mkdir(parents=True)
    groups = {family: [] for family in FAMILIES}
    for title, items in ranges.items():
        home = next(m for m in manifest if m["slug"] != "full-range" and any(s["name"] == title for s in m["sections"]))
        first = next(s["page"] for s in home["sections"] if s["name"] == title)
        page = {id(item): first + n for n, chunk in enumerate(pages_of(items)) for item in chunk}
        for item in items:
            path = path_of(item)
            rgb = _average(path)
            file = f"{sum(map(len, groups.values())):03d}.webp"
            with Image.open(path) as photo:
                side = min(photo.size)
                left, top = (photo.width - side) // 2, (photo.height - side) // 2
                photo.convert("RGB").crop((left, top, left + side, top + side)).resize((300, 300), Image.LANCZOS).save(out / file, quality=74, method=6)
            groups[_family(item["name"] or item["code"], rgb)].append({
                "file": file, "code": item["code"], "name": item["name"], "range": title, "slug": home["slug"],
                "page": page[id(item)], "light": round(sum(rgb) / 3)})
    for family, members in groups.items():
        members.sort(key=lambda s: int(s["file"][:3]) * .618034 % 1)
        for n, shade in enumerate(members):
            # Mix the families evenly, so the first rows show every colour, and
            # step through each family so they show many ranges too.
            shade.update(family=FAMILIES.index(family), mix=(n + .5) / len(members))
    everything = [s for members in groups.values() for s in members]
    return sorted(everything, key=lambda s: (s.pop("mix"), s["family"]))


def drawings(photo_url):
    """Name -> (svg drawing, x, y, width, height of the part to show)."""
    find = lambda name, code: (photo_url(name, code), cover_art.TILE.get(name))
    m, e, n2, tl = "Mayur 0.8", "Embroidered Leatherette", "Mayur Nappa 2.0", "Mayur Turkish Leather"
    square = (0, 0, 1000, 1000)
    return {
        "hero": (scene(find(m, "M-23"), (find(e, "Design 3"), find(m, "M-27")), [
            (cover_art.lounge_chair, (find(n2, "10"), find(n2, "10")), 500, 1010, 390),
            (car_seat, (find(m, "M-10"), find(e, "Design 5")), 90, 1135, 400),
            (tote, (find(m, "M-12"), find(m, "M-10"), "#2a201c"), 900, 1130, 390)]), -170, 0, 1340, 1190),
        "seat-covers": (_stand(car_seat, (find(tl, "Creta Ivory"), find(tl, "XUV Cherry Perforated"), "#8f2430"), 690, 850, 480)
                        + _stand(car_seat, (find(m, "M-10"), find(e, "Design 4"), "#e2454f"), 330, 940, 560), *square),
        "car-mats": (_place(mat(find("Matting", "Coffee Barfi"), "translate(330 60) rotate(9 400 500) scale(.86)", "#050505")
                            + mat(find("Matting", "Tan Barfi"), "translate(0 190) rotate(-7 400 500) scale(.92)", "#2a1a12"), "translate(80 0) scale(.82)"), *square),
        "roof-lining": (rolls([find("Auto Roof Fabric", name) for name in ("Grey", "Light Beige", "Velvet Black")]), *square),
        "sofas-chairs": (_stand(armchair, (find("Velvet", "V-6"), find("Velvet", "VQ-6")), 500, 930, 860), *square),
        "bags": (_stand(tote, (find(n2, "10"), find(n2, "7"), "#a8743c"), 690, 850, 500)
                 + _stand(quilted_bag, (find(e, "Design 1"), find(n2, "8")), 330, 940, 560), *square),
        "bus-seats": (_place(bus_seat(find(m, "M-27"), find("Bus Fabric", "Design 2")), "translate(110 20) scale(.78)"), *square),
    }


def draw(photo_url, run_chrome, tmp, out):
    out.mkdir(parents=True)
    for name, (art, x, y, w, h) in drawings(photo_url).items():
        width = 1500 if name == "hero" else 800
        height = round(width * h / w)
        page, shot = tmp / f"web-{name}.html", tmp / f"web-{name}.png"
        page.write_text(f'<!doctype html><style>body{{margin:0;background:transparent}}</style>'
                        f'<svg viewBox="{x} {y} {w} {h}" style="display:block;width:100vw;height:100vh">{cover_art.DEFS}{art}</svg>', encoding="utf-8")
        run_chrome("web", tmp, f"--window-size={width},{height}", "--hide-scrollbars",
                   "--default-background-color=00000000", f"--screenshot={shot}", page.as_uri())
        with Image.open(shot) as image:
            image.save(out / f"{name}.webp", quality=84, method=6)
