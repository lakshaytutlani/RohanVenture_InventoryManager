"""Pictures and shade list for the public web page, made from the same photos
as the catalogues. Called by build.py; writes into static/catalogues/web/."""

import colorsys
import re

from PIL import Image, ImageChops, ImageFilter, ImageStat

import cover_photos

# Colour families for the shade finder. The label decides when it names a
# colour; labels such as "Dzire" or "Xylo" are sorted by the photo itself.
FAMILIES = ["Black", "Grey", "Cream and beige", "Tan and brown", "Red and pink", "Blue", "Yellow, orange and green"]
WORDS = [
    (r"black", "Black"),
    (r"potato pink|dusty pink|beige|cream|ivory|white|camel beige", "Cream and beige"),
    (r"charcoal|gr[ea]y|slaty|silver|mouse", "Grey"),
    (r"^red|coral|wine|cherry|ruby|maroon|pink|bright red|\bred$", "Red and pink"),
    (r"^(royal |dark |aqua )?blue|teal|turquoise", "Blue"),
    (r"yellow|orange|mustard|^(sage |olive |dark )?green", "Yellow, orange and green"),
    (r"tan|taupe|coffee|brown|camel|khaki|rust|golden", "Tan and brown"),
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


# Prints whose large areas of light and dark are the design, not the shop light.
PRINTED = {"Bus Fabric", "BMD Car Fabric", "Turkish Print Suede"}


def _repeat(tile):
    """Cut a regular pattern (quilting, mat textures) to one repeat, so that it
    continues across the joins. A repeat is a slanted box with sides a and b.
    Returns it as a square with the matrix that turns a place on the fabric into
    a place on that square, or None when no clean repeat is found."""
    grey = tile.convert("L").filter(ImageFilter.GaussianBlur(2.5))

    def misses(size, shifts):  # how badly the photo matches itself when moved
        small = grey.resize((size, size), Image.BOX)
        spread = max(ImageStat.Stat(small).stddev[0], .5)
        for dx, dy in shifts:
            a = small.crop((max(dx, 0), max(dy, 0), size + min(dx, 0), size + min(dy, 0)))
            b = small.crop((max(-dx, 0), max(-dy, 0), size - max(dx, 0), size - max(dy, 0)))
            yield ImageStat.Stat(ImageChops.difference(a, b)).mean[0] / spread, dx, dy
    at = {(dx, dy): miss for miss, dx, dy in misses(64, ((x, y) for y in range(0, 42) for x in range(-41, 42) if x * x + y * y > 80))}
    dips = sorted((miss, x, y) for (x, y), miss in at.items()
                  if all(at.get((x + i, y + j), 9) >= miss for i in (-1, 0, 1) for j in (-1, 0, 1)))[:16]
    fine = []
    for _, x, y in dips:
        near = ((3 * x + i, 3 * y + j) for i in range(-3, 4) for j in range(-3, 4))
        miss, dx, dy = min(misses(192, near))
        fine.append((miss, dx / 192, dy / 192))
    best = None
    for n, (m1, ax, ay) in enumerate(fine):
        for m2, bx, by in fine[n + 1:]:
            area, xs, ys = ax * by - ay * bx, (0, ax, bx, ax + bx), (0, ay, by, ay + by)
            if abs(area) < .03 or max(max(xs) - min(xs), max(ys) - min(ys)) > .93:
                continue
            cost = max(m1, m2) + abs(area) * .15
            if max(m1, m2) < 1 and (best is None or cost < best[0]):
                best = cost, (ax, ay, bx, by) if area > 0 else (bx, by, ax, ay)
    if not best:
        return None
    ax, ay, bx, by = best[1]
    left, top = (.5 - (ax + bx) * .53, .5 - (ay + by) * .53)
    soft, full = 24, 408
    piece = tile.transform((full, full), Image.AFFINE, (ax, bx, left * 384, ay, by, top * 384), Image.BICUBIC)
    # Fade in from what follows the last row and column, so the joins meet.
    fade = Image.linear_gradient("L").resize((full, soft))
    piece.paste(Image.composite(piece.crop((0, 0, full, soft)), piece.crop((0, 384, full, full)), fade), (0, 0))
    fade = Image.linear_gradient("L").rotate(90).resize((soft, full))
    piece.paste(Image.composite(piece.crop((0, 0, soft, full)), piece.crop((384, 0, full, full)), fade), (0, 0))
    area = ax * by - ay * bx
    return piece.crop((0, 0, 384, 384)), [round(v / area, 4) for v in (by, -bx, -ay, ax)]


def _tile(square, title, label):
    """The fabric for the Car Studio: the photo with uneven light taken out, so
    that it can repeat across a seat. Returns it with its average colour, and the
    matrix of one repeat when the pattern is a regular one."""
    tile = square.resize((384, 384), Image.LANCZOS)
    mean = tile.resize((1, 1), Image.BOX).getpixel((0, 0))
    if title not in PRINTED:
        # Blur with mirrored edges, then move every area to the average colour.
        wide = Image.new("RGB", (768, 768))
        for x, y, turned in ((192, 192, tile), (-192, 192, tile.transpose(Image.FLIP_LEFT_RIGHT)), (576, 192, tile.transpose(Image.FLIP_LEFT_RIGHT))):
            wide.paste(turned, (x, y))
        middle = wide.crop((0, 192, 768, 576)).transpose(Image.FLIP_TOP_BOTTOM)
        wide.paste(middle, (0, -192))
        wide.paste(middle, (0, 576))
        light = wide.filter(ImageFilter.GaussianBlur(56)).crop((192, 192, 576, 576))
        tile = Image.merge("RGB", [
            Image.frombytes("L", t.size, bytes(min(255, round(a * m / max(b, 1))) for a, b in zip(t.tobytes(), l.tobytes())))
            for t, l, m in zip(tile.split(), light.split(), mean)])
    regular = title in ("Matting", "Embroidered Leatherette") or re.search("quilted|perforated|punch", label, re.I)
    tile, repeat = regular and _repeat(tile) or (tile, None)
    return tile, {"hex": "#%02x%02x%02x" % mean, **({"repeat": repeat} if repeat else {})}


def shades(ranges, manifest, pages_of, path_of, out, tiles):
    """Save a small square and a Car Studio tile of every photo, and return the
    list for the pages."""
    out.mkdir(parents=True)
    tiles.mkdir(parents=True)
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
                square = photo.convert("RGB").crop((left, top, left + side, top + side))
            square.resize((300, 300), Image.LANCZOS).save(out / file, quality=74, method=6)
            tile, look = _tile(square, title, f'{item["code"]} {item["name"]}')
            tile.save(tiles / file, quality=80, method=6)
            groups[_family(item["name"] or item["code"], rgb)].append({
                "file": file, "code": item["code"], "name": item["name"], "range": title, "slug": home["slug"],
                "page": page[id(item)], "light": round(sum(rgb) / 3), **look})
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
