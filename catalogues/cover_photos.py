"""Cover photographs. The studio photos in covers/ are AI-generated scenes; the
sofa, chairs, bag and seats in them are recoloured here to shades from our own
swatch photos, so every catalogue gets its own colour theme."""

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageStat

HERE = Path(__file__).resolve().parent / "covers"
A4 = (1680, 2376)


def colour_of(path):
    """The average colour of the middle of a swatch photo."""
    with Image.open(path) as photo:
        w, h = photo.size
        return photo.convert("RGB").crop((w // 5, h // 5, w * 4 // 5, h * 4 // 5)).resize((1, 1), Image.BOX).getpixel((0, 0))


def _area(size, points, feather=1.2, width=900):
    """A soft mask from points measured on a copy that is `width` wide."""
    scale = size[0] / width
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).polygon([(x * scale, y * scale) for x, y in points], fill=255)
    return mask.filter(ImageFilter.GaussianBlur(feather))


def _ramp(low, high):
    return [max(0, min(255, round((v - low) * 255 / (high - low)))) for v in range(256)]


def _hue(photo, centre, spread, sat=(70, 110)):
    """Where the photo has this hue (0-255) and is colourful enough."""
    hue, saturation, _ = photo.convert("HSV").split()
    near = hue.point([255 if min(abs(v - centre), 256 - abs(v - centre)) <= spread else 0 for v in range(256)])
    return ImageChops.multiply(near, saturation.point(_ramp(*sat))).filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.GaussianBlur(1))


def _less(mask, *others):
    for other in others:
        mask = ImageChops.subtract(mask, other)
    return mask


def _paint(photo, mask, rgb, lift=1.0):
    """Give the masked part a new colour, keeping its folds, grain and shine."""
    light = photo.convert("L")
    middle = max(20, min(200, ImageStat.Stat(light, mask).mean[0]))
    top = max(middle + 30, min(255, middle * 2.6))
    rgb = tuple(min(235, round(v * lift)) for v in rgb)
    dark = tuple(round(v * .04) for v in rgb)
    shine = tuple(round(v + (255 - v) * .62) for v in rgb)
    painted = ImageOps.colorize(light, dark, shine, rgb, blackpoint=4, whitepoint=round(top), midpoint=round(middle))
    return Image.composite(painted, photo, mask)


def _open(name):
    with Image.open(HERE / name) as photo:
        return photo.convert("RGB")


def lounge(wall, sofa, chair, bag, panel=None):
    """Sofa, quilted car seat, lounge chair and handbag."""
    photo = _open("studio-1.jpg")
    size = photo.size
    red = ImageChops.lighter(ImageChops.multiply(_hue(photo, 252, 13, (110, 150)), _area(size, [(455, 735), (670, 735), (670, 960), (455, 960)], 3)),
                             _area(size, [(486, 806), (520, 800), (600, 806), (642, 816), (655, 926), (628, 946), (470, 928)], 2))
    teal = ImageChops.lighter(ImageChops.multiply(_hue(photo, 130, 28, (22, 50)), _area(size, [(495, 510), (870, 510), (870, 760), (495, 760)], 3)),
                              _area(size, [(512, 625), (612, 578), (655, 530), (700, 524), (820, 532), (848, 556), (850, 630), (795, 725), (720, 742), (545, 712), (512, 680)], 2))
    teal = _less(teal, red)
    seat = _area(size, [(152, 700), (166, 684), (166, 610), (180, 545), (205, 505), (224, 490), (240, 435), (252, 426), (316, 426), (328, 435),
                        (342, 490), (372, 525), (396, 570), (407, 620), (406, 684), (424, 698), (424, 760), (412, 855), (175, 855), (160, 820)])
    couch = _area(size, [(47, 512), (56, 500), (117, 476), (117, 426), (124, 418), (418, 416), (425, 421), (432, 417), (718, 418), (726, 426),
                         (726, 476), (770, 481), (793, 497), (798, 530), (700, 520), (640, 540), (560, 660), (520, 679), (52, 679)])
    couch = _less(couch, seat, _area(size, [(503, 620), (530, 595), (605, 572), (650, 522), (700, 518), (820, 524), (855, 550), (858, 640), (800, 740), (560, 740), (505, 690)]))
    legs = Image.new("L", size, 0)
    for leg in ([(535, 730), (552, 733), (528, 805), (516, 805)], [(638, 745), (656, 745), (654, 792), (642, 792)],
                [(718, 748), (738, 748), (743, 866), (730, 866)], [(786, 730), (806, 728), (834, 822), (822, 826)]):
        legs = ImageChops.lighter(legs, _area(size, leg))
    room = _less(Image.new("L", size, 255), couch, seat, teal, red, legs)
    out = _paint(photo, room, wall)
    out = _paint(out, couch, sofa)
    out = _paint(out, teal, chair)
    out = _paint(out, red, bag)
    if panel:
        quilt = ImageChops.lighter(_area(size, [(236, 516), (340, 516), (352, 580), (355, 728), (219, 728), (219, 580)]),
                                   _area(size, [(222, 732), (358, 732), (392, 768), (390, 800), (370, 812), (215, 812), (192, 795), (192, 768)]))
        out = _paint(out, quilt, panel)
    return out


# The sports seat in studio-2.jpg.
SEAT = [(661, 505), (680, 480), (708, 455), (718, 405), (735, 392), (780, 392), (797, 405), (806, 455), (835, 480), (856, 505),
        (842, 560), (845, 655), (850, 675), (838, 733), (675, 733), (664, 680), (672, 650), (670, 560)]
SLOTS = ([(678, 482), (704, 463), (709, 471), (706, 476), (684, 488)], [(781, 464), (809, 477), (808, 486), (800, 487), (779, 473)])


def _room(photo, wall, skip):
    """Paint the wall; the floor gets a darker, greyer version of its colour."""
    size = photo.size
    split = 684
    grey = sum(wall) / 3
    floor = tuple(round((v * .55 + grey * .45) * .75) for v in wall)
    for part, rgb in (([(0, 0), (900, 0), (900, split), (0, split)], wall), ([(0, split), (900, split), (900, 1200), (0, 1200)], floor)):
        photo = _paint(photo, _less(_area(size, part, .8), *skip), rgb)
    return photo


def office(wall, sofa, bag, seat, middle, accent):
    """Sofa, handbag, office chair and sports seat."""
    photo = _open("studio-2.jpg")
    size = photo.size
    yellow = ImageChops.multiply(_hue(photo, 30, 11, (105, 150)), _area(size, [(225, 630), (400, 630), (400, 800), (225, 800)], 2))
    orange = ImageChops.multiply(_hue(photo, 18, 15, (95, 135)), _area(size, [(378, 425), (610, 425), (610, 685), (378, 685)], 3))
    shell = _area(size, SEAT)
    grey = ImageChops.lighter(_area(size, [(706, 559), (803, 559), (809, 580), (809, 671), (704, 671), (704, 580)]),
                              _area(size, [(692, 674), (820, 674), (824, 690), (686, 690)]))
    navy = ImageChops.multiply(_less(shell, grey), _hue(photo, 157, 24, (35, 75)))
    couch = _area(size, [(38, 548), (48, 531), (112, 526), (112, 494), (118, 488), (333, 488), (340, 493), (347, 488), (480, 488), (600, 534),
                         (640, 538), (645, 550), (641, 708), (40, 708)])
    couch = _less(ImageChops.multiply(couch, _hue(photo, 252, 14, (80, 125))), yellow, orange)
    desk = ImageChops.lighter(_area(size, [(456, 640), (454, 590), (470, 505), (488, 446), (503, 431), (592, 430), (606, 446), (606, 540), (588, 640)]),
                              _area(size, [(381, 650), (386, 628), (450, 628), (580, 640), (590, 650), (585, 676), (520, 680), (384, 672)]))
    for slot in SLOTS:
        shell = _less(shell, _area(size, slot))
    out = _room(photo, wall, (couch, yellow, orange, shell, desk))
    for mask, rgb in ((couch, sofa), (yellow, bag), (orange, accent), (navy, seat), (grey, middle)):
        out = _paint(out, mask, rgb)
    return out


def coach(wall, seat, fabric):
    """Two seats side by side, with real bus fabric on the middle panels."""
    photo = _open("studio-2.jpg")
    size = photo.size
    shell = _area(size, SEAT)
    panel = _area(size, [(714, 506), (738, 498), (776, 498), (800, 506), (803, 556), (809, 582), (809, 671), (704, 671), (704, 582), (706, 556)], 1.6)
    cushion = _area(size, [(694, 675), (818, 675), (823, 689), (688, 689)], 1.6)
    for slot in SLOTS:
        shell = _less(shell, _area(size, slot))
    out = _room(photo, wall, (shell,))
    out = _paint(out, _less(shell, panel, cushion), seat)
    # Even out the two-tone middle of the seat, then lay the fabric over it.
    light = photo.convert("L")
    grey = _area(size, [(706, 559), (803, 559), (809, 582), (809, 671), (704, 671), (704, 582)], .8)
    light = Image.composite(light.point(lambda v: min(255, round(v * 1.3))), light.point(lambda v: min(255, round(v * 3.6))), ImageChops.lighter(grey, cushion))
    scale = size[0] / 900
    box = [round(n * scale) for n in (686, 496, 826, 692)]
    with Image.open(fabric) as swatch:
        cloth = ImageOps.fit(swatch.convert("RGB"), (box[2] - box[0], box[3] - box[1]), Image.LANCZOS)
    sheet = Image.new("RGB", size)
    sheet.paste(cloth, box[:2])
    out = Image.composite(ImageChops.multiply(sheet, Image.merge("RGB", [light] * 3)), out, ImageChops.lighter(panel, cushion))
    x0, y0, y1 = round(652 * scale), round(195 * scale), round(195 * scale) + round((900 - 652) * scale * 2 * A4[1] / A4[0])
    half = out.crop((x0, y0, size[0], y1))
    pair = Image.new("RGB", (half.width * 2, half.height))
    pair.paste(half, (0, 0))
    pair.paste(ImageOps.mirror(half), (half.width, 0))
    return pair


def parlour(wall=None, sofa=None, chair=None, bag=None):
    """Long sofa, armchair and handbag; the wide picture on the website."""
    photo = _open("studio-3.jpg")
    size = photo.size
    area = lambda points, feather=1.2: _area(size, points, feather, 1000)
    teal = ImageChops.multiply(_hue(photo, 128, 26, (40, 75)), area([(655, 295), (970, 295), (970, 520), (655, 520)], 3))
    teal = ImageChops.lighter(teal, area([(666, 380), (682, 374), (796, 364), (824, 310), (836, 306), (948, 310), (957, 318), (944, 492), (826, 512), (668, 468)], 2))
    red = ImageChops.multiply(_hue(photo, 251, 14, (105, 145)), area([(350, 455), (520, 455), (520, 625), (350, 625)], 2))
    red = ImageChops.lighter(red, area([(376, 512), (497, 512), (510, 620), (362, 620)], 2))
    couch = area([(101, 352), (112, 344), (174, 334), (174, 305), (184, 296), (612, 296), (620, 305), (620, 336), (668, 340), (677, 350),
                  (677, 372), (664, 382), (664, 495), (101, 495)])
    couch = _less(ImageChops.multiply(couch, _hue(photo, 17, 14, (70, 105))), red, teal)
    if wall:
        photo = _paint(photo, _less(Image.new("L", size, 255), couch, teal, red), wall)
    for mask, rgb in ((couch, sofa), (teal, chair), (red, bag)):
        if rgb:
            photo = _paint(photo, mask, rgb)
    return photo


def _tall(photo):
    """Turn the wide picture into a page by continuing the wall and floor."""
    photo = photo.crop((round(photo.width * .07), 0, round(photo.width * .985), photo.height))
    photo = photo.resize((A4[0], round(photo.height * A4[0] / photo.width)), Image.LANCZOS)
    top = (A4[1] - photo.height) * 3 // 5
    flipped, page = ImageOps.flip(photo), Image.new("RGB", A4)
    page.paste(flipped, (0, top - photo.height))
    page.paste(flipped, (0, top + photo.height))
    page.paste(photo, (0, top))
    return page


def swatches(paths, printed=False):
    """Layers of the real fabric, one over the other, for materials that are
    better shown as cloth than as furniture. A print is not repeated."""
    w, h = A4
    page = Image.new("RGB", A4, (12, 12, 14))
    top, step, drop = round(h * .17), round(h * .6 / len(paths)), round(w * .2)
    for n, path in enumerate(paths):
        y = top + n * step
        with Image.open(path) as photo:
            size = (w, step + drop + 40) if printed else (w // 2, w // 2)
            cloth = ImageOps.fit(photo.convert("RGB"), size, Image.LANCZOS)
        sheet = Image.new("RGB", A4)
        flipped = ImageOps.mirror(cloth)
        if printed:
            sheet.paste(cloth, (0, y))
            sheet.paste(ImageOps.flip(cloth), (0, y + cloth.height))
        for row in range(0 if printed else -(-h // cloth.height)):
            for x, piece in ((0, cloth), (w // 2, flipped)):
                sheet.paste(piece if row % 2 == 0 else ImageOps.flip(piece), (x, row * cloth.height))
        edge = Image.new("L", A4, 0)
        ImageDraw.Draw(edge).polygon([(0, y + drop), (w, y), (w, h), (0, h)], fill=255)
        shadow = ImageChops.offset(edge, 0, -26).filter(ImageFilter.GaussianBlur(30)).point(lambda v: round(v * .75))
        ImageDraw.Draw(shadow).rectangle((0, 0, w, max(0, y - 120)), fill=0)
        page = Image.composite(Image.new("RGB", A4), page, shadow)
        # Light falls on the edge and fades further down the fold.
        fall = Image.linear_gradient("L").resize((w, step + drop)).point(lambda v: 255 - round(v * .42))
        light = Image.new("L", A4, 148)
        light.paste(fall, (0, y))
        page = Image.composite(ImageChops.multiply(sheet, Image.merge("RGB", [light] * 3)), page, edge)
    return page


def website(name, photo_of):
    """The photos on the public page: the wide one and a square for each use."""
    c = lambda name, code: colour_of(photo_of(name, code))
    if name == "hero":
        photo = parlour()
        return photo.crop((round(photo.width * .04), round(photo.height * .1), photo.width, round(photo.height * .94)))
    if name == "seat-covers":
        photo, box = _open("studio-seat.jpg"), (.05, 0, 1, .95)
    elif name == "sofas-chairs":
        photo, box = parlour((40, 44, 52), c("Velvet", "V-6"), c("Velvet", "V-5")), (.5, .24, .995, .8566)
    elif name == "bags":
        photo, box = parlour(), (.25, .5, .63, .9733)
    elif name == "bus-seats":
        photo, box = coach((24, 40, 84), (44, 52, 74), photo_of("Bus Fabric", "Design 2")), (.0, .27, .5, .6237)
    elif name == "roof-lining":
        photo, box = Image.new("RGB", (900, 900), (12, 12, 14)), (0, 0, 1, 1)
        for n, code in enumerate(("1", "9", "10", "8")):
            with Image.open(photo_of("Auto Roof Fabric", code)) as swatch:
                photo.paste(ImageOps.fit(swatch.convert("RGB"), (447, 447), Image.LANCZOS), (n % 2 * 453, n // 2 * 453))
    w, h = photo.size
    return ImageOps.fit(photo.crop((round(box[0] * w), round(box[1] * h), round(box[2] * w), round(box[3] * h))), (900, 900), Image.LANCZOS)


def cover(slug, photo_of):
    """The finished A4 cover photo, or None if this cover is drawn instead."""
    c = lambda name, code: colour_of(photo_of(name, code))
    m, n2, sk, pu, k, tl = "Mayur 0.8", "Mayur Nappa 2.0", "Mayur Sakka 0.8", "Mayur Sakka Pro 0.9", "Mayur Kabbo 0.95", "Mayur Turkish Leather"
    e, h, s, pn, v = "Embroidered Leatherette", "Polynova Sherpa", "Stanley", "Polynova Sakka", "Velvet"
    if slug == "full-range":
        photo = _open("studio-1.jpg")
    elif slug == "phoenix":
        ph = "Phoenix"
        photo = ImageOps.mirror(lounge((44, 36, 58), c(ph, "19"), c(ph, "18"), c(ph, "10"), c(ph, "3")))
    elif slug == "smooth-leather":
        sl = "Smooth Leather"
        photo = lounge((34, 40, 38), c(sl, "3P"), c(sl, "18"), c(sl, "2"), c(sl, "11"))
    elif slug == "mayur-08":
        photo = _open("studio-2.jpg")
    elif slug == "mayur-nappa-2":
        photo = lounge((22, 62, 62), c(n2, "2"), c(n2, "10"), c(n2, "7"), c(n2, "3"))
    elif slug == "mayur-sakka-08":
        photo = office((58, 32, 66), c(sk, "9"), c(sk, "7"), c(sk, "1P"), c(sk, "2"), c(sk, "7"))
    elif slug == "mayur-sakka-pro":
        photo = ImageOps.mirror(lounge((92, 46, 22), c(pu, "M-7"), c(pu, "M-11"), c(pu, "M-6"), c(pu, "M-6")))
    elif slug == "mayur-kabbo":
        photo = ImageOps.mirror(office((30, 58, 38), c(k, "K-10"), c(k, "K-9"), c(k, "K-5"), c(k, "K-3"), c(k, "K-1")))
    elif slug == "mayur-turkish":
        photo = lounge((26, 46, 78), c(tl, "Creta Ivory"), c(tl, "XUV Cherry"), c(tl, "Tan"), c(tl, "XUV Cherry Perforated"))
    elif slug == "polynova-sakka":
        photo = lounge((62, 26, 34), c(pn, "N-2"), c(pn, "N-9"), c(pn, "N-7"), c(pn, "N-7"))
    elif slug == "stanley":
        photo = office((104, 50, 16), c(s, "ST-2"), c(s, "ST-11"), c(s, "ST-3"), c(s, "ST-12"), c(s, "ST-11"))
    elif slug == "coventry":
        cv = "Coventry"
        photo = ImageOps.mirror(office((26, 38, 66), c(cv, "Dark Grey"), c(cv, "Red"), c(cv, "Blue"), c(cv, "Beige"), c(cv, "Red")))
    elif slug == "sherpa":
        photo = ImageOps.mirror(lounge((70, 54, 38), c(h, "Coffee"), c(h, "Beige"), c(h, "Tan"), c(h, "Tan")))
    elif slug == "embroidered-leatherette":
        photo = lounge((52, 54, 60), c(e, "Design 1"), c(e, "Design 3"), c(e, "Design 1"))
    elif slug == "auto-roof-fabric":
        photo = swatches([photo_of("Auto Roof Fabric", code) for code in ("10", "5", "8", "1", "9")])
    elif slug == "turkish-print-suede":
        photo = swatches([photo_of("Turkish Print Suede", code) for code in ("Blue Golden", "Golden", "Red Golden", "Golden Grey")], printed=True)
    elif slug == "bmd-car-fabric":
        photo = coach((46, 48, 52), (38, 38, 42), photo_of("BMD Car Fabric", "Design 3"))
    elif slug == "velvet":
        photo = _tall(parlour((56, 34, 66), c(v, "V-6"), c(v, "V-5"), c(v, "V-4")))
    elif slug == "bus-fabric":
        photo = coach((24, 40, 84), (44, 52, 74), photo_of("Bus Fabric", "Design 2"))
    else:
        return None
    photo = ImageOps.fit(photo, A4, Image.LANCZOS)
    # Darken the top and bottom so the white text always reads clearly.
    shade = Image.new("L", (1, A4[1]))
    for y in range(A4[1]):
        part = y / A4[1]
        shade.putpixel((0, y), round(255 * max(0, min(.55, (.26 - part) * 3), min(.86, (part - .7) * 7))))
    return Image.composite(Image.new("RGB", A4, (8, 8, 10)), photo, shade.resize(A4))
