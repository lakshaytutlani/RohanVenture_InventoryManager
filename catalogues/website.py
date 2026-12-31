"""Pictures and shade list for the public web page, made from the same photos
as the catalogues. Called by build.py; writes into static/catalogues/web/."""

import colorsys
import re

from PIL import Image

import cover_photos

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
            rgb = cover_photos.colour_of(path)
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


def pictures(photo_path, mats, out):
    """The photos on the page. `mats` is the finished Car Matting cover."""
    out.mkdir(parents=True)
    for name in ("hero", "seat-covers", "sofas-chairs", "bags", "bus-seats", "roof-lining"):
        photo = cover_photos.website(name, photo_path)
        photo.thumbnail((1800, 1800), Image.LANCZOS)
        photo.save(out / f"{name}.webp", quality=82, method=5)
    with Image.open(mats) as page:
        w, h = page.size
        page.convert("RGB").crop((0, round(h * .43 - w / 2), w, round(h * .43 + w / 2))).resize((900, 900), Image.LANCZOS).save(
            out / "car-mats.webp", quality=82, method=5)
