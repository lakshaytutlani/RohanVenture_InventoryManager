"""Build the downloadable PDF catalogues in static/catalogues/.

To update a catalogue, change the photos in catalogues/photos/ and double-click
"Update catalogues.command" (or run: python catalogues/build.py). See
catalogues/HOW TO UPDATE.md. The web app only serves the results.

Needs pymupdf, pillow and Google Chrome (set CHROME to its path if it isn't in
the default macOS location).
"""

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

import fitz  # PyMuPDF
from PIL import Image, ImageOps

import cover_art
import cover_photos
import website

HERE = Path(__file__).resolve().parent
PHOTOS = HERE / "photos"
COVERS = HERE / "covers"
OUT = HERE.parent / "static" / "catalogues"
CHROME = os.environ.get(
    "CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
)
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
MAX_PER_PAGE = 16

# "Fire retardant" rather than "fire proof": coated fabric resists fire but is
# not proof against it.
SAFE = ["Water proof", "Fire retardant"]
PROOF = ["Scratch proof"] + SAFE
STRETCH = ["Stretch proof"] + PROOF
USES = "For seat covers, sofas, chairs and bags."

# Folder name in photos/ (without its number): (reference, features)
RANGES = {
    "Phoenix": ("", ["0.8 mm thickness", "Sakka quality"] + SAFE),
    "Smooth Leather": ("", ["1.5 mm+ thickness", "Soft touch", "Pen proof", "Scratch proof"]),
    "Mayur 0.8": ("RF-1", PROOF),
    "Mayur Nappa 2.0": ("", SAFE),
    "Mayur Sakka 0.8": ("", ["0.8 mm thickness"] + SAFE),
    "Mayur Sakka Pro 0.9": ("RF-11", ["0.9 mm+ thickness"] + STRETCH),
    "Mayur Kabbo 0.95": ("RF-12", STRETCH),
    "Mayur Turkish Leather": ("RF-20", ["1.2 mm+ thickness", "Tear proof", "Zero peel off"] + STRETCH),
    "Polynova Sakka": ("RF-15", ["1 mm+ thickness", "Ultra soft"] + STRETCH),
    "Stanley": ("RF-18", ["Tumbled", "1 mm thickness", "Leather look"] + SAFE),
    "Coventry": ("", SAFE),
    "Polynova Sherpa": ("", ["0.8 mm thickness", "Bajra design"] + SAFE),
    "Matting": ("", ["Leaf, barfi, chain and plain"]),
    "Embroidered Leatherette": ("", ["Diamond quilting", "Plain and perforated"] + SAFE),
    "Auto Roof Fabric": ("", ["Non-woven", "Imported foam", "15+ colours"]),
    "BMD Car Fabric": ("", ["Prints and plains", "Imported foam"]),
    "Bus Fabric": ("", ["Laminated", "Unlaminated"]),
    "Velvet": ("", ["Plain and quilted", "Imported non-woven", "15+ colours"]),
    "Turkish Print Suede": ("", ["Furnishing", "Heavy GSM", "Imported"]),
}

# A highlighted line on the range's pages, such as the makes it is original to.
ORIGINAL = {
    "Phoenix": "Our best-selling material",
    "Smooth Leather": "Our most premium material",
    "Mayur Sakka Pro 0.9": "Original OEM material of Maruti",
    "Mayur Turkish Leather": "Original material of BMW, Audi and Mercedes",
    "Bus Fabric": "Original fabric of Volvo, Eicher and other bus brands",
}

# slug, title, description, ranges (None = all). One range to a catalogue,
# apart from the Full Range. Covers: cover_photos.py
CATALOGUES = [
    ("full-range", "Full Range", "Materials for seat covers, sofas, chairs, bags and more.", None),
    ("phoenix", "Phoenix", "Our best seller. Top Sakka quality, 0.8 mm thick, in 20 colours.", ["Phoenix"]),
    ("smooth-leather", "Smooth Leather", "Our most premium material. 1.5 mm+ thick, soft touch, pen and scratch proof.", ["Smooth Leather"]),
    ("mayur-08", "Mayur 0.8", f"27 colours in a grained leather finish. {USES}", ["Mayur 0.8"]),
    ("mayur-nappa-2", "Mayur Nappa 2.0", f"Soft creased nappa in 11 colours. {USES}", ["Mayur Nappa 2.0"]),
    ("mayur-sakka-08", "Mayur Sakka 0.8", f"Smooth 0.8 mm finish in 11 colours. {USES}", ["Mayur Sakka 0.8"]),
    ("mayur-sakka-pro", "Mayur Sakka Pro 0.9", "0.9 mm+ thickness, plain and punched. Original OEM material of Maruti.", ["Mayur Sakka Pro 0.9"]),
    ("mayur-kabbo", "Mayur Kabbo 0.95", f"Creased leather look in 11 colours. {USES}", ["Mayur Kabbo 0.95"]),
    ("mayur-turkish", "Mayur Turkish Leather", "Original material of BMW, Audi and Mercedes. 1.2 mm+ thick.", ["Mayur Turkish Leather"]),
    ("polynova-sakka", "Polynova Sakka", f"Ultra soft, 1 mm+ thick, in 14 colours. {USES}", ["Polynova Sakka"]),
    ("stanley", "Stanley", f"Tumbled leather look, 1 mm thick, in 14 colours. {USES}", ["Stanley"]),
    ("coventry", "Coventry", f"Leatherette in 7 colours. {USES}", ["Coventry"]),
    ("sherpa", "Polynova Sherpa", f"Bajra design, 0.8 mm thickness. {USES}", ["Polynova Sherpa"]),
    ("embroidered-leatherette", "Embroidered Leatherette", f"Diamond-quilted designs. {USES}",
     ["Embroidered Leatherette"]),
    ("car-matting", "Car Matting", "Leaf, barfi, chain and plain designs.", ["Matting"]),
    ("auto-roof-fabric", "Auto Roof Fabric", "Roof lining backed with imported foam.", ["Auto Roof Fabric"]),
    ("bmd-car-fabric", "BMD Car Fabric", "Prints and plains backed with imported foam.", ["BMD Car Fabric"]),
    ("velvet", "Velvet", "Plain and quilted velvet for seats, sofas and furnishing.", ["Velvet"]),
    ("turkish-print-suede", "Turkish Print Suede", "Imported heavy GSM suede for sofas and furnishing.", ["Turkish Print Suede"]),
    ("bus-fabric", "Bus Fabric", "Original fabric of Volvo, Eicher and other bus brands.", ["Bus Fabric"]),
]

CSS = """
@page { size: 210mm 297mm; margin: 0 }
* { box-sizing: border-box; margin: 0; padding: 0 }
body { font-family: "Avenir Next", "Helvetica Neue", Arial, sans-serif; color: #f5f1ea;
  -webkit-print-color-adjust: exact; print-color-adjust: exact }
.page { width: 210mm; height: 297mm; background: #0b0b0d; position: relative; overflow: hidden; break-after: page }
.page:last-child { break-after: auto }
a { color: inherit; text-decoration: none }
img { display: block; object-fit: cover }
h1, h2 { font-weight: 800; letter-spacing: -.02em; line-height: 1.02 }

.cover > img { position: absolute; inset: 0; width: 100%; height: 100% }
.cover .brand { position: absolute; left: 14mm; right: 14mm; top: 15mm; font-size: 47pt; font-weight: 800; letter-spacing: -.025em; line-height: 1; white-space: nowrap }
.cover .since { position: absolute; left: 14.5mm; top: 34.5mm; font-size: 13pt; font-weight: 500 }
.cover .what { position: absolute; left: 14mm; right: 14mm; top: 233mm }
.cover h1 { font-size: 40pt; color: #FFBD58 }
.cover h1.long { font-size: 35pt }
.cover p { font-size: 13pt; margin-top: 2.5mm }
.cover .foot { position: absolute; left: 14mm; right: 14mm; bottom: 11mm; display: flex; justify-content: space-between; font-size: 10pt; line-height: 1.45 }
.cover .foot b { display: block }

.hero { position: absolute; inset: 0 0 auto 0; height: 74mm }
.hero .strip { position: absolute; top: 0; height: 74mm; width: 52mm; clip-path: polygon(20mm 0, 52mm 0, 32mm 100%, 0 100%) }
.hero .title { position: absolute; left: 14mm; bottom: 9mm; width: 70mm }
.hero .ref { font-size: 16pt; font-weight: 700; color: #FFBD58; margin-bottom: 1mm }
.hero h2 { font-size: 27pt }
.hero ul { list-style: none; margin-top: 4mm; font-size: 9.5pt; line-height: 1.4; color: #d5cec3; columns: 2; column-gap: 4mm; width: 66mm }
.hero .packed { bottom: 7mm }
.hero .packed h2 { font-size: 22pt }
.hero .packed ul { margin-top: 2.5mm }
.hero .orig { margin-top: 2mm; font-size: 11pt; font-weight: 600; line-height: 1.25; color: #FFBD58 }
.hero li { break-inside: avoid }
.tiles { position: absolute; inset: 75mm 0 11mm 0; display: flex; flex-direction: column; gap: 1mm }
.row { flex: 1; min-height: 0; display: flex; gap: 1mm }
.tile { flex: 1; min-width: 0; position: relative }
.tile img { width: 100%; height: 100% }
.tile div { position: absolute; left: 2mm; bottom: 2mm; max-width: calc(100% - 4mm); background: #fffdf8; color: #1d1a17; border-radius: 1.6mm; padding: 1.3mm 2.8mm 1.2mm; line-height: 1.2 }
.tile b { display: block; font-size: 11.5pt; font-weight: 700 }
.tile span { display: block; font-size: 9pt; font-weight: 500; color: #4d463f }
.pf { position: absolute; inset: auto 14mm 3.4mm 14mm; display: flex; justify-content: space-between; font-size: 9pt; color: #b5aea3 }

.contents { padding: 18mm 0 0 }
.contents h2 { font-size: 32pt; margin: 0 14mm 9mm }
.contents .list { height: 252mm; display: flex; flex-direction: column; gap: 1mm }
.contents a { flex: 1; min-height: 0; display: flex; align-items: center; font-size: 13.5pt; font-weight: 700 }
.contents a > span { flex: none; width: 80mm; padding-left: 14mm; display: flex; justify-content: space-between; padding-right: 6mm }
.contents em { font-style: normal; color: #FFBD58 }
.contents i { flex: 1 1 0; min-width: 0; height: 100%; display: flex }
.contents i img { flex: 1 1 0; width: 0; min-width: 0; height: 100% }

.full img { width: 100%; height: 100% }
.full div { position: absolute; left: 0; bottom: 16mm; background: #0b0b0d; padding: 6mm 12mm 6mm 14mm }
.full h2 { font-size: 27pt; color: #FFBD58 }
.full p { font-size: 12pt; margin-top: 1.5mm }

.contact .top { height: 128mm; width: 100%; clip-path: polygon(0 0, 100% 0, 100% 78%, 0 100%) }
.contact .in { padding: 4mm 16mm 0 }
.contact h2 { font-size: 36pt; margin-bottom: 11mm }
.contact h3 { font-size: 11pt; color: #FFBD58; margin-bottom: 1.5mm }
.contact .cols { display: grid; grid-template-columns: 1fr 1fr; gap: 10mm; font-size: 13pt; line-height: 1.5 }
.contact .note { position: absolute; left: 16mm; bottom: 12mm; font-size: 10pt; line-height: 1.5; color: #d5cec3; width: 145mm }
"""


def fail(message):
    raise SystemExit(f"\nCould not update the catalogues:\n  {message}\n")


def load_ranges(tmp):
    """Read photos/<NN range>/<NN code - name>.jpg. The leading number sets the
    order; the rest of the file name is the label printed on the photo."""
    ranges, problems = {}, []
    folders = sorted(p for p in PHOTOS.iterdir() if p.is_dir())
    for folder in folders:
        title = re.sub(r"^\d+\s+", "", folder.name)
        if title not in RANGES:
            problems.append(f'Folder "{folder.name}" is not a known range. Add "{title}" to RANGES in build.py.')
            continue
        items, seen = [], {}
        for path in folder.iterdir():
            if path.name.startswith("."):
                continue
            where = f"{folder.name}/{path.name}"
            match = re.match(r"^(\d+)\s+(.+)$", path.stem)
            if path.suffix.lower() not in PHOTO_TYPES:
                problems.append(f"{where}: use a JPG or PNG photo.")
                continue
            if not match:
                problems.append(f'{where}: the name must start with a number, like "05 M-5 - Cream.jpg".')
                continue
            code, _, name = match.group(2).partition(" - ")
            code, name = code.strip(), name.strip()
            if code.lower() in seen:
                problems.append(f'{where}: "{code}" is also used by {seen[code.lower()]}.')
                continue
            seen[code.lower()] = path.name
            thumb = tmp / f"{len(ranges):02d}-{len(items):03d}.jpg"
            try:
                with Image.open(path) as photo:
                    image = ImageOps.exif_transpose(photo).convert("RGB")
            except OSError:
                problems.append(f"{where}: this photo can't be opened.")
                continue
            image.thumbnail((1000, 1000) if min(image.size) * 1.4 < max(image.size) else (680, 680), Image.LANCZOS)
            image.save(thumb, quality=82)
            items.append({"order": (int(match.group(1)), path.name), "code": code, "name": name,
                          "image": thumb.as_uri()})
        if not items:
            problems.append(f'Folder "{folder.name}" has no photos.')
            continue
        ranges[title] = sorted(items, key=lambda item: item["order"])
    for title in RANGES:
        if title not in ranges and not any(f'{title}"' in p for p in problems):
            problems.append(f'There is no photo folder for "{title}".')
    if problems:
        fail("\n  ".join(problems))
    return ranges


def split_evenly(items, parts):
    """Split into parts whose sizes differ by at most one, bigger ones first."""
    size, extra = divmod(len(items), parts)
    out, start = [], 0
    for n in range(parts):
        end = start + size + (n < extra)
        out.append(items[start:end])
        start = end
    return out


def pages_of(items):
    return split_evenly(items, -(-len(items) // MAX_PER_PAGE))


def spread(items, count):
    """count items picked evenly from across the list (repeating if short)."""
    return [items[int(n * len(items) / count)] for n in range(count)]


def img(item, extra=""):
    return f'<img src="{item["image"]}"{extra}>'


def cover_html(title, desc, art):
    return (f'<div class="page cover"><img src="{art.as_uri()}"><div class="brand">ROHAN FABRICS</div>'
            '<div class="since">Leatherette, fabrics and furnishing materials since 1989</div>'
            f'<div class="what"><h1{" class=long" if len(title) > 24 else ""}>{html.escape(title)}</h1><p>{html.escape(desc)}</p></div>'
            '<div class="foot"><div><b>2209/65, Abdul Aziz Road</b>Karol Bagh, New Delhi 110005</div>'
            "<div><b>18/7-8, Basement, Keltron Chamber</b>Arya Samaj Road, Karol Bagh, New Delhi 110005</div>"
            "<div><b>98993 16016</b>98111 39534</div></div></div>")


def photo_finder(slug, ranges):
    def photo_url(name, code):
        for item in ranges[name]:
            if code is None or item["code"] == code:
                return item["image"]
        # The colour was renamed or removed: use the first one instead.
        print(f'Note: the {slug} cover uses {name} "{code}", which has no photo now. Using another colour.')
        return ranges[name][0]["image"]
    return photo_url


def photo_path(slug, ranges):
    url = photo_finder(slug, ranges)
    return lambda name, code: url2pathname(urlparse(url(name, code)).path)


def draw_cover(slug, ranges, tmp):
    """Make the cover picture as one flat A4 image: a photo, or the car mats."""
    art = tmp / f"{slug}-art.jpg"
    picture = cover_photos.cover(slug, photo_path(slug, ranges))
    if picture is None:
        if slug != "car-matting":
            raise RuntimeError(f"{slug} has no cover picture. Add one to cover_photos.py.")
        page, shot = tmp / f"{slug}-art.html", tmp / f"{slug}-art.png"
        page.write_text(f"<!doctype html><style>body{{margin:0}}</style>{cover_art.car_mats(photo_finder(slug, ranges))}", encoding="utf-8")
        run_chrome(slug, tmp, "--window-size=840,1188", "--force-device-scale-factor=2", "--hide-scrollbars",
                   f"--screenshot={shot}", page.as_uri())
        picture = Image.open(shot).convert("RGB")
    picture.save(art, quality=88)
    return art


def range_page(title, items, number, anchor):
    ref, features = RANGES[title]
    original = f'<div class="orig">{html.escape(ORIGINAL[title])}</div>' if title in ORIGINAL else ""
    # Strips must end at the page edge: Chrome shrinks the whole page to fit
    # anything that sticks out, leaving a white border.
    lefts = [84 + n * 32.6 for n in range(4)]
    strips = "".join(img(item, f' class="strip" style="left:{x:.1f}mm;width:{min(52, 210 - x):.1f}mm"')
                     for x, item in zip(lefts, spread(items, 4)))
    cols = 2 if len(items) <= 4 else 3 if len(items) <= 9 else 4
    rows = ""
    for row in split_evenly(items, -(-len(items) // cols)):
        rows += '<div class="row">' + "".join(
            f'<div class="tile">{img(i)}<div><b>{html.escape(i["code"])}</b>'
            + (f'<span>{html.escape(i["name"])}</span>' if i["name"] else "") + "</div></div>"
            for i in row) + "</div>"
    return (f'<div class="page"{anchor}><div class="hero">{strips}<div class="title{" packed" if original else ""}">'
            + (f'<div class="ref">{ref}</div>' if ref else "")
            + f'<h2>{html.escape(title)}</h2>{original}<ul>{"".join(f"<li>{f}</li>" for f in features)}</ul></div></div>'
            f'<div class="tiles">{rows}</div><div class="pf"><span>Rohan Fabrics Pvt. Ltd.</span>'
            f"<span>Call 98993 16016 to order</span><span>{number}</span></div></div>")


def render(entry, ranges, art):
    """Returns (html, page count, [(range, first page number)])."""
    slug, title, desc, names = entry
    names = names or list(ranges)
    pages = [cover_html(title, desc, art)]
    has_contents = len(names) > 2
    number, listing, body, sections = 3 if has_contents else 2, [], [], []
    for name in names:
        sections.append({"name": name, "page": number})
        listing.append(f'<a href="#r{number}"><span>{html.escape(name)}<em>{number}</em></span>'
                       f'<i>{"".join(img(i) for i in spread(ranges[name], min(7, len(ranges[name]))))}</i></a>')
        for n, chunk in enumerate(pages_of(ranges[name])):
            body.append(range_page(name, chunk, number, f' id="r{number}"' if n == 0 else ""))
            number += 1
        if name == "Embroidered Leatherette":
            body.append(f'<div class="page full"><img src="{(COVERS / "seat-1.jpg").as_uri()}"><div>'
                        "<h2>On the seat</h2><p>Diamond-stitched panels on finished car seats.</p></div></div>")
            number += 1
    if has_contents:
        pages.append(f'<div class="page contents"><h2>In this catalogue</h2><div class="list">{"".join(listing)}</div></div>')
    pages += body
    pages.append(f"""<div class="page contact"><img class="top" src="{(COVERS / 'seat-2.jpg').as_uri()}"><div class="in">
<h2>Visit or call us</h2><div class="cols">
<div><h3>Abdul Aziz Road showroom</h3>2209/65, Abdul Aziz Road,<br>Karol Bagh, New Delhi 110005</div>
<div><h3>Keltron Chamber showroom</h3>18/7-8, Basement, Keltron Chamber,<br>Arya Samaj Road, Karol Bagh,<br>New Delhi 110005</div>
<div><h3>Phone</h3><a href="tel:+919899316016">98993 16016</a><br><a href="tel:+919811139534">98111 39534</a><br><a href="tel:+919910406016">99104 06016</a></div>
<div><h3>Email</h3><a href="mailto:rohanfabrics@yahoo.com">rohanfabrics@yahoo.com</a></div></div></div>
<p class="note">Colours are photographed and can look different on screen or in print. Please check a sample, and call to confirm stock, before you order.</p></div>""")
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><title>Rohan Fabrics - {html.escape(title)}</title>'
            f'<style>{CSS}</style><body>{"".join(pages)}</body></html>'), len(pages), sections


def run_chrome(slug, tmp, *args):
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/chrome-{slug}",
                    "--allow-file-access-from-files", *args], check=True, capture_output=True, timeout=90)


def check_photos(slug, doc, sections, ranges, pages):
    """Stop the build if any sample on a website page is not the photo that
    belongs to its label."""
    def middle(image, box):
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        part = image.crop([round(v) for v in (x0 + w * .35, y0 + h * .38, x0 + w * .65, y0 + h * .58)])
        return part.resize((1, 1), Image.BOX).getpixel((0, 0))

    for section in sections:
        for n, items in enumerate(pages_of(ranges[section["name"]])):
            number = section["page"] + n
            sheet = doc[number - 1]
            tiles = sheet.get_image_info()[4:]  # after the four strips at the top
            if len(tiles) != len(items):
                raise RuntimeError(f"{slug}: page {number} has {len(tiles)} photos for {len(items)} labels")
            with Image.open(pages / f"{number:02d}.webp") as shown:
                shown = shown.convert("RGB")
            scale = shown.width / sheet.rect.width
            for item, tile in zip(items, tiles):
                with Image.open(url2pathname(urlparse(item["image"]).path)) as photo:
                    want = middle(photo.convert("RGB"), (0, 0, *photo.size))
                got = middle(shown, [v * scale for v in tile["bbox"]])
                if max(abs(a - b) for a, b in zip(want, got)) > 22:
                    raise RuntimeError(f'{slug}: page {number} shows the wrong photo for {section["name"]} {item["code"]}')


def build(entry, ranges, tmp):
    slug, title, desc = entry[:3]
    page, raw, pdf = tmp / f"{slug}.html", tmp / f"{slug}.pdf", tmp / f"rohan-fabrics-{slug}.pdf"
    content, expected, sections = render(entry, ranges, draw_cover(slug, ranges, tmp))
    page.write_text(content, encoding="utf-8")
    run_chrome(slug, tmp, "--no-pdf-header-footer", f"--print-to-pdf={raw}", page.as_uri())
    doc = fitz.open(raw)
    if len(doc) != expected:
        raise RuntimeError(f"{slug}: expected {expected} pages, got {len(doc)}")
    for number, sheet in enumerate(doc, 1):
        corner = sheet.get_pixmap(dpi=72, clip=fitz.Rect(sheet.rect.x1 - 4, sheet.rect.y1 - 4, sheet.rect.x1 - 2, sheet.rect.y1 - 2))
        if min(corner.pixel(0, 0)) > 245:
            raise RuntimeError(f"{slug}: page {number} has a white border, something sticks out of the page")
    doc[0].get_pixmap(dpi=60).save(tmp / f"{slug}.jpg", jpg_quality=85)
    doc.save(pdf, garbage=4, deflate=True)
    # The same pages as images, for the viewer on the website. Read the saved
    # file again: saving renumbers the photos inside `doc`, and drawing from it
    # afterwards can put a photo under another one's label.
    doc.close()
    doc = fitz.open(pdf)
    pages, digest = tmp / "pages" / slug, hashlib.sha256()
    pages.mkdir(parents=True)
    for number, sheet in enumerate(doc, 1):
        pix = sheet.get_pixmap(dpi=160)
        image = pages / f"{number:02d}.webp"
        Image.frombytes("RGB", (pix.width, pix.height), pix.samples).save(image, quality=78, method=4)
        digest.update(image.read_bytes())
    check_photos(slug, doc, sections, ranges, pages)
    return {"slug": slug, "version": digest.hexdigest()[:10], "sections": sections,
            "page_width": pix.width, "page_height": pix.height, "title": title, "description": desc, "file": pdf.name, "cover": f"{slug}.jpg",
            "pages": expected, "size_mb": round(pdf.stat().st_size / 1e6, 1)}


def main():
    if not Path(CHROME).exists():
        fail("Google Chrome was not found. Install it, or set CHROME to its path.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) \
            else tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        ranges = load_ranges(tmp)
        with ThreadPoolExecutor(3) as pool:
            manifest = list(pool.map(lambda entry: build(entry, ranges, tmp), CATALOGUES))
        website.pictures(photo_path("website", ranges), tmp / "car-matting-art.jpg", tmp / "web" / "art")
        shades = website.shades(ranges, manifest, pages_of, lambda item: url2pathname(urlparse(item["image"]).path), tmp / "web" / "shades", tmp / "web" / "tiles")
        (tmp / "web" / "shades.json").write_text(json.dumps({"families": website.FAMILIES, "shades": shades}), encoding="utf-8")
        # Only replace the published files once every catalogue has built.
        OUT.mkdir(parents=True, exist_ok=True)
        for m in manifest:
            for name in (m["file"], m["cover"]):
                (OUT / name).write_bytes((tmp / name).read_bytes())
        for folder in ("pages", "web"):
            shutil.rmtree(OUT / folder, ignore_errors=True)
            shutil.copytree(tmp / folder, OUT / folder)
        # Drop the files of catalogues that no longer exist.
        current = {name for m in manifest for name in (m["file"], m["cover"])}
        for old in [*OUT.glob("*.pdf"), *OUT.glob("*.jpg")]:
            if old.name not in current:
                old.unlink()
        (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for m in manifest:
        print(f'{m["title"]}: {m["pages"]} pages, {m["size_mb"]} MB')


if __name__ == "__main__":
    main()
