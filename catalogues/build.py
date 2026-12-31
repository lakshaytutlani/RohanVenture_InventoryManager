"""Build the downloadable PDF catalogues in static/catalogues/.

To update a catalogue, change the photos in catalogues/photos/ and double-click
"Update catalogues.command" (or run: python catalogues/build.py). See
catalogues/HOW TO UPDATE.md. The web app only serves the results.

Needs pymupdf, pillow and Google Chrome (set CHROME to its path if it isn't in
the default macOS location).
"""

import html
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
PHOTOS = HERE / "photos"
COVERS = HERE / "covers"
OUT = HERE.parent / "static" / "catalogues"
CHROME = os.environ.get(
    "CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
)
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
MAX_PER_PAGE = 16

PROOF = ["Scratch proof", "Water proof", "Fire retardant"]
STRETCH = ["Stretch proof"] + PROOF

# Folder name in photos/ (without its number): (reference, features)
RANGES = {
    "Mayur 0.8": ("RF-1", PROOF),
    "Mayur New Nappa": ("RF-10", STRETCH),
    "Mayur Sakka PU": ("RF-11", STRETCH),
    "Mayur Kabbo 0.95": ("RF-12", STRETCH),
    "Mayur Turkish Leather": ("RF-20", ["1.2 mm+ quality", "Zero peel off"] + STRETCH),
    "Polynova Nappa": ("RF-15", STRETCH),
    "Stanley": ("RF-18", ["Tumbled", "1 mm thickness", "Leather look"]),
    "Coventry": ("", []),
    "Matting": ("", ["Leaf, barfi, chain and plain"]),
    "Embroidered Leatherette": ("", ["Diamond quilting", "Plain and perforated"]),
    "Auto Roof Fabric": ("", ["Non-woven", "Imported foam", "15+ colours"]),
    "BMD Car Fabric": ("", ["Prints and plains", "Imported foam"]),
    "Bus Fabric": ("", ["Laminated", "Unlaminated"]),
    "Velvet": ("", ["Plain and quilted", "Imported non-woven", "15+ colours"]),
    "Turkish Print Suede": ("", ["Furnishing", "Heavy GSM", "Imported"]),
}

# slug, title, description, ranges (None = all), cover photo in covers/
CATALOGUES = [
    ("full-range", "Full Range", "Every leatherette and fabric range in one catalogue.", None, "cover-front-seats.jpg"),
    ("mayur-leatherette", "Mayur Leatherette", "Mayur 0.8, New Nappa, Sakka PU, Kabbo and Turkish.",
     ["Mayur 0.8", "Mayur New Nappa", "Mayur Sakka PU", "Mayur Kabbo 0.95", "Mayur Turkish Leather"], "cover-back-seat.jpg"),
    ("nappa-stanley", "Nappa, Stanley & Coventry", "Polynova Nappa, Stanley and Coventry leatherette.",
     ["Polynova Nappa", "Stanley", "Coventry"], "cover-front-seats.jpg"),
    ("embroidered-leatherette", "Embroidered Leatherette", "Diamond-quilted designs for seat covers.",
     ["Embroidered Leatherette"], "cover-back-seat.jpg"),
    ("car-matting", "Car Matting", "Leaf, barfi, chain and plain designs.", ["Matting"], "cover-matting.jpg"),
    ("car-furnishing-fabrics", "Car & Furnishing Fabrics", "Auto roof, BMD, velvet and print suede.",
     ["Auto Roof Fabric", "BMD Car Fabric", "Velvet", "Turkish Print Suede"], "cover-velvet.jpg"),
    ("bus-fabric", "Bus Fabric", "Woven seat fabric designs for buses and coaches.", ["Bus Fabric"], "cover-bus.jpg"),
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

.cover > img, .cover > svg { position: absolute; inset: 0; width: 100%; height: 100% }
.cover .name { position: absolute; left: 14mm; top: 21mm }
.cover .since { font-size: 13pt; font-style: italic; font-weight: 500 }
.cover .name b { display: block; font-size: 71pt; line-height: .98; font-weight: 800; letter-spacing: -.025em; margin: 3mm 0 2.5mm }
.cover .name span { font-size: 17pt; font-weight: 700 }
.ribbon { position: absolute; left: 0; top: 196mm; width: 210mm; height: 23mm; background: #0b0b0d }
.shade { position: absolute; inset: 219mm 0 0 0; background: rgba(11, 11, 13, .8) }
.ribbon img { position: absolute; top: 0; width: 34mm; height: 23mm; clip-path: polygon(7mm 0, 33.4mm 0, 26.4mm 100%, 0 100%) }
.cover .what { position: absolute; left: 14mm; right: 14mm; top: 227mm }
.cover h1 { font-size: 35pt; color: #FFBD58 }
.cover p { font-size: 12.5pt; margin-top: 2mm }
.cover .foot { position: absolute; left: 14mm; right: 14mm; bottom: 11mm; display: flex; justify-content: space-between; font-size: 10pt; line-height: 1.45 }
.cover .foot b { display: block }

.hero { position: absolute; inset: 0 0 auto 0; height: 74mm }
.hero .strip { position: absolute; top: 0; height: 74mm; width: 52mm; clip-path: polygon(20mm 0, 52mm 0, 32mm 100%, 0 100%) }
.hero .title { position: absolute; left: 14mm; bottom: 9mm; width: 70mm }
.hero .ref { font-size: 16pt; font-weight: 700; color: #FFBD58; margin-bottom: 1mm }
.hero h2 { font-size: 27pt }
.hero ul { list-style: none; margin-top: 4mm; font-size: 9.5pt; line-height: 1.4; color: #d5cec3; columns: 2; column-gap: 4mm; width: 66mm }
.hero li { break-inside: avoid }
.tiles { position: absolute; inset: 75mm 0 11mm 0; display: flex; flex-direction: column; gap: 1mm }
.row { flex: 1; min-height: 0; display: flex; gap: 1mm }
.tile { flex: 1; min-width: 0; position: relative }
.tile img { width: 100%; height: 100% }
.tile div { position: absolute; left: 0; bottom: 0; max-width: 100%; background: #0b0b0d; padding: 1.6mm 3.2mm 1.5mm 2.8mm; line-height: 1.2 }
.tile b { display: block; font-size: 11.5pt; font-weight: 700 }
.tile span { display: block; font-size: 9pt; color: #d5cec3 }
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


def halftone(cx, cy, reach, step=2.7):
    """A fading cluster of dots around (cx, cy) in mm, echoing the older catalogues."""
    dots, half = [], int(reach / step)
    for row in range(-half, half + 1):
        for col in range(-half, half + 1):
            dx, dy = (col + (row % 2) / 2) * step, row * step * .87
            angle = math.atan2(dy, dx)
            edge = reach * (.72 + .2 * math.sin(3 * angle + cx) + .08 * math.sin(7 * angle))
            size = 1.12 * (1 - math.hypot(dx, dy) / edge)
            if size > .1:
                dots.append(f'<circle cx="{cx + dx:.1f}" cy="{cy + dy:.1f}" r="{size:.2f}"/>')
    return "".join(dots)


def cover_html(title, desc, cover, items):
    ribbon = "".join(img(i, f' style="left:{n * 27 - 7}mm"') for n, i in enumerate(spread(items, 8)))
    dots = halftone(196, 12, 50) + halftone(207, 176, 42)
    return (f'<div class="page cover"><img src="{(COVERS / cover).as_uri()}">'
            f'<svg viewBox="0 0 210 297" fill="#f5f1ea">{dots}</svg>'
            '<div class="name"><div class="since">Serving generations since 1989</div>'
            "<b>ROHAN<br>FABRICS</b><span>PVT LTD</span></div>"
            f'<div class="shade"></div><div class="ribbon">{ribbon}</div><div class="what"><h1>{html.escape(title)}</h1><p>{html.escape(desc)}</p></div>'
            '<div class="foot"><div><b>2209/65, Abdul Aziz Road</b>Karol Bagh, New Delhi 110005</div>'
            "<div><b>18/7-8, Basement, Keltron Chamber</b>Arya Samaj Road, Karol Bagh, New Delhi 110005</div>"
            "<div><b>98993 16016</b>98111 39534</div></div></div>")


def range_page(title, items, number, anchor):
    ref, features = RANGES[title]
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
    return (f'<div class="page"{anchor}><div class="hero">{strips}<div class="title">'
            + (f'<div class="ref">{ref}</div>' if ref else "")
            + f'<h2>{html.escape(title)}</h2><ul>{"".join(f"<li>{f}</li>" for f in features)}</ul></div></div>'
            f'<div class="tiles">{rows}</div><div class="pf"><span>Rohan Fabrics Pvt. Ltd.</span>'
            f"<span>Call 98993 16016 to order</span><span>{number}</span></div></div>")


def render(entry, ranges):
    """Returns (html, page count)."""
    slug, title, desc, names, cover = entry
    names = names or list(ranges)
    everything = [item for name in names for item in ranges[name]]
    pages = [cover_html(title, desc, cover, everything)]
    has_contents = len(names) > 2
    number, listing, body = 3 if has_contents else 2, [], []
    for name in names:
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
            f'<style>{CSS}</style><body>{"".join(pages)}</body></html>'), len(pages)


def build(entry, ranges, tmp):
    slug, title, desc = entry[:3]
    page, raw, pdf = tmp / f"{slug}.html", tmp / f"{slug}.pdf", tmp / f"rohan-fabrics-{slug}.pdf"
    content, expected = render(entry, ranges)
    page.write_text(content, encoding="utf-8")
    subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/chrome-{slug}",
         "--allow-file-access-from-files", "--no-pdf-header-footer", f"--print-to-pdf={raw}", page.as_uri()],
        check=True, capture_output=True, timeout=90)
    doc = fitz.open(raw)
    if len(doc) != expected:
        raise RuntimeError(f"{slug}: expected {expected} pages, got {len(doc)}")
    for number, sheet in enumerate(doc, 1):
        corner = sheet.get_pixmap(dpi=72, clip=fitz.Rect(sheet.rect.x1 - 4, sheet.rect.y1 - 4, sheet.rect.x1 - 2, sheet.rect.y1 - 2))
        if min(corner.pixel(0, 0)) > 245:
            raise RuntimeError(f"{slug}: page {number} has a white border, something sticks out of the page")
    doc[0].get_pixmap(dpi=60).save(tmp / f"{slug}.jpg", jpg_quality=85)
    doc.save(pdf, garbage=4, deflate=True)
    return {"title": title, "description": desc, "file": pdf.name, "cover": f"{slug}.jpg",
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
        # Only replace the published files once every catalogue has built.
        OUT.mkdir(parents=True, exist_ok=True)
        for m in manifest:
            for name in (m["file"], m["cover"]):
                (OUT / name).write_bytes((tmp / name).read_bytes())
        (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for m in manifest:
        print(f'{m["title"]}: {m["pages"]} pages, {m["size_mb"]} MB')


if __name__ == "__main__":
    main()
