"""Draws the cover artwork: furniture, bags, seats and mats covered in the real
materials from photos/. Used by build.py; each drawing is an inline SVG."""

from itertools import count

_ids = count()

HEAD = "M388 62C420 38 580 38 612 62C640 84 644 170 626 206C606 232 394 232 374 206C356 170 360 84 388 62Z"
BACK = ("M338 262C400 236 600 236 662 262C738 292 768 372 780 512C796 672 806 800 786 896"
        "L214 896C194 800 204 672 220 512C232 372 262 292 338 262Z")
BACK_IN = "M392 300C440 284 560 284 608 300C644 420 652 700 648 896L352 896C348 700 356 420 392 300Z"
SEAT = ("M206 872C300 836 700 836 794 872C850 902 874 1010 862 1092C852 1146 800 1160 716 1160"
        "L284 1160C200 1160 148 1146 138 1092C126 1010 150 902 206 872Z")
SEAT_IN = "M352 880C440 862 560 862 648 880C676 940 690 1010 692 1072C600 1092 400 1092 308 1072C310 1010 324 940 352 880Z"
BUS_BACK = ("M318 70C400 40 600 40 682 70C742 92 764 150 770 260L792 896L208 896L230 260C236 150 258 92 318 70Z")
BUS_IN = "M352 118C420 96 580 96 648 118C676 134 684 170 688 260L700 896L300 896L312 260C316 170 324 134 352 118Z"
BUS_SEAT_IN = "M300 880C420 862 580 862 700 880C722 940 738 1010 740 1078C620 1098 380 1098 260 1078C262 1010 278 940 300 880Z"


# Size of one photo tile on the drawing, so grain and quilting look true to
# scale. Ranges not listed fill the whole panel with a single photo.
TILE = {"Mayur 0.8": 230, "Mayur Nappa 2.0": 560, "Mayur Sakka 0.8": 520, "Mayur Sakka Pro 0.9": 330, "Mayur Kabbo 0.95": 420, "Mayur Turkish Leather": 330,
        "Stanley": 420, "Polynova Sherpa": 330, "Embroidered Leatherette": 330, "Velvet": 330, "Turkish Print Suede": 420}


def _material(photo, box):
    """The photo tiled over a box, mirrored so the tiles join up."""
    url, size = photo
    x, y, w, h = box
    if not size:
        return f'<image href="{url}" x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid slice"/>'
    k, s = f"t{next(_ids)}", size
    one = f'<image href="{url}" width="{s + 1}" height="{s + 1}" preserveAspectRatio="xMidYMid slice"'
    # Centre a tile on the panel so quilting is symmetrical.
    ox, oy = x + w / 2 - s / 2, y
    return (f'<pattern id="{k}" patternUnits="userSpaceOnUse" x="{ox}" y="{oy}" width="{2 * s}" height="{2 * s}">'
            f'{one}/>{one} transform="translate({2 * s} 0) scale(-1 1)"/>{one} transform="translate(0 {2 * s}) scale(1 -1)"/>'
            f'{one} transform="translate({2 * s} {2 * s}) scale(-1 -1)"/></pattern>'
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#{k})"/>')


def _panel(path, photo, box, shade=.62, seam=True):
    """One padded panel: the material, rounded with soft light and shade."""
    x, y, w, h = box
    k = f"p{next(_ids)}"
    area = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#%s)"/>'
    line = f'<path d="{path}" fill="none" stroke="#000" stroke-opacity=".6" stroke-width="5"/>' if seam else ""
    return (f'<clipPath id="{k}"><path d="{path}" clip-rule="evenodd"/></clipPath><g clip-path="url(#{k})">{_material(photo, box)}'
            + area % "side" + area % "top"
            + f'<path d="{path}" fill="none" stroke="#000" stroke-opacity="{shade}" stroke-width="52" filter="url(#soft)"/>'
            f'<path d="{path}" fill="none" stroke="#fff" stroke-opacity=".14" stroke-width="6" filter="url(#fine)"/></g>{line}')


def _stitch(path, colour):
    return (f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="3.4" stroke-dasharray="11 7" '
            'stroke-linecap="round" stroke-opacity=".9"/>')


def car_seat(body, insert, stitch="#f5f1ea"):
    side_l = "M372 312C334 430 328 700 330 868"
    side_r = "M628 312C666 430 672 700 670 868"
    return ('<ellipse cx="500" cy="1168" rx="420" ry="34" fill="#000" opacity=".75" filter="url(#soft)"/>'
            '<path d="M440 200V280M560 200V280" stroke="#8d8d92" stroke-width="17"/>'
            + _panel(BACK, body, (180, 230, 640, 680)) + _panel(BACK_IN, insert, (330, 270, 340, 640), .5)
            + _stitch(side_l, stitch) + _stitch(side_r, stitch)
            + _panel(HEAD, body, (340, 30, 320, 210), .5)
            + _panel(SEAT, body, (110, 830, 780, 340)) + _panel(SEAT_IN, insert, (290, 850, 420, 250), .5)
            + _stitch("M334 884C304 946 290 1012 290 1086C400 1108 600 1108 710 1086C710 1012 696 946 666 884", stitch))


def bus_seat(body, insert):
    return ('<ellipse cx="500" cy="1168" rx="420" ry="34" fill="#000" opacity=".75" filter="url(#soft)"/>'
            '<path d="M352 96C340 -8 660 -8 648 96" fill="none" stroke="#FFBD58" stroke-width="20"/>'
            + _panel(BUS_BACK, body, (190, 40, 620, 870)) + _panel(BUS_IN, insert, (290, 90, 420, 820), .42)
            + _panel(SEAT, body, (110, 830, 780, 340)) + _panel(BUS_SEAT_IN, insert, (240, 850, 520, 260), .42))


def armchair(body, insert):
    back = "M250 250C330 190 670 190 750 250C790 290 800 420 800 700L200 700C200 420 210 290 250 250Z"
    inner = "M296 292C370 246 630 246 704 292C732 330 738 460 738 700L262 700C262 460 268 330 296 292Z"
    cushion = "M236 664C330 640 670 640 764 664C784 690 786 770 772 806C670 828 330 828 228 806C214 770 216 690 236 664Z"
    front = "M214 796L786 796L786 960C780 978 220 978 214 960Z"
    arm = "M92 560C96 496 236 496 240 560C250 700 250 860 246 968C240 986 112 986 106 968C92 850 88 700 92 560Z"
    arm_r = "M908 560C904 496 764 496 760 560C750 700 750 860 754 968C760 986 888 986 894 968C908 850 912 700 908 560Z"
    return ('<ellipse cx="500" cy="1078" rx="450" ry="30" fill="#000" opacity=".75" filter="url(#soft)"/>'
            '<path d="M150 970L166 1074H192L206 970ZM794 970L808 1074H834L850 970Z" fill="#8a5f1f"/>'
            + _panel(back, body, (190, 190, 620, 520)) + _panel(inner, insert, (250, 230, 500, 480), .5)
            + _panel(front, body, (200, 790, 600, 190)) + _panel(cushion, body, (205, 630, 590, 200))
            + _panel(arm, body, (80, 500, 180, 490), .55) + _panel(arm_r, body, (740, 500, 180, 490), .55))


def mat(photo, transform, edge="#111"):
    shape = ("M150 90C260 60 520 52 640 70C690 78 706 110 706 160L720 330C730 372 770 384 772 430L778 900"
             "C778 950 750 972 700 974L170 974C120 972 96 950 96 900L104 160C106 116 118 98 150 90Z")
    return (f'<g transform="{transform}"><path d="{shape}" fill="#000" opacity=".7" transform="translate(16 26)" filter="url(#soft)"/>'
            + _panel(shape, photo, (80, 40, 710, 950), .3, seam=False)
            + f'<path d="{shape}" fill="none" stroke="{edge}" stroke-width="24"/>'
            f'<path d="{shape}" fill="none" stroke="#f5f1ea" stroke-opacity=".55" stroke-width="2.5" stroke-dasharray="10 7"/></g>')


GOLD = "#d9a04a"
FIRST = None  # stands for the first photo in a range


def _shadow(cx, cy, rx, ry=30):
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="#000" opacity=".75" filter="url(#soft)"/>'


def _tube(path, colour, width):
    """A rounded cord or metal tube."""
    return (f'<g fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="{path}" stroke="#000" stroke-opacity=".7" stroke-width="{width + 6}"/>'
            f'<path d="{path}" stroke="{colour}" stroke-width="{width}"/>'
            f'<path d="{path}" stroke="#fff" stroke-opacity=".28" stroke-width="{width * .22:.1f}"/></g>')


def _place(art, transform):
    return f'<g transform="{transform}">{art}</g>'


def tote(body, trim, cord):
    shape = "M176 420C300 404 700 404 824 420L900 1070C904 1116 880 1136 836 1136L164 1136C120 1136 96 1116 100 1070Z"
    base = "M118 916C300 936 700 936 882 916L900 1070C904 1116 880 1136 836 1136L164 1136C120 1136 96 1116 100 1070Z"
    tab = "M{0} 470L{1} 470L{1} 610C{1} 640 {0} 640 {0} 610Z"
    tabs = "".join(_panel(tab.format(x, x + 64), trim, (x, 470, 64, 170), .3)
                   + f'<circle cx="{x + 32}" cy="478" r="24" fill="none" stroke="{GOLD}" stroke-width="11"/>'
                   + f'<circle cx="{x + 32}" cy="596" r="8" fill="{GOLD}"/>' for x in (292, 644))
    return (_shadow(500, 1140, 430) + _tube("M350 440C340 60 660 60 650 440", "#241c18", 26)
            + _panel(shape, body, (90, 400, 820, 740)) + _panel(base, trim, (90, 910, 820, 230), .5)
            + _stitch("M190 446C320 432 680 432 810 446", "#f5f1ea") + _stitch("M120 896C300 916 700 916 880 896", "#f5f1ea")
            + _tube("M324 478C318 130 682 130 676 478", cord, 30) + tabs)


def duffel(body, trim):
    shape = "M130 560C150 440 260 400 500 400C740 400 850 440 870 560C900 720 900 860 880 960C868 1010 820 1024 760 1024L240 1024C180 1024 132 1010 120 960C100 860 100 720 130 560Z"
    end_l = "M130 560C140 500 172 460 226 436C196 600 196 860 226 1024C170 1022 130 1006 120 960C100 860 100 720 130 560Z"
    end_r = "M870 560C860 500 828 460 774 436C804 600 804 860 774 1024C830 1022 870 1006 880 960C900 860 900 720 870 560Z"
    strap = "M{0} 402L{1} 402L{1} 1024L{0} 1024Z"
    pocket = "M400 690L600 690L600 900C600 924 590 934 566 934L434 934C410 934 400 924 400 900Z"
    return (_shadow(500, 1032, 440) + _tube("M322 420C330 150 670 150 678 420", "#1f1815", 26)
            + _panel(shape, body, (90, 390, 820, 640))
            + _panel(end_l, trim, (90, 430, 140, 600), .4) + _panel(end_r, trim, (770, 430, 140, 600), .4)
            + "".join(_panel(strap.format(x, x + 58), trim, (x, 400, 58, 630), .25)
                      + _stitch(f"M{x + 9} 420V1010M{x + 49} 420V1010", "#f5f1ea") for x in (293, 649))
            + _panel(pocket, body, (395, 685, 210, 255), .4) + _stitch("M412 716H588", "#f5f1ea")
            + _tube("M322 640C300 250 700 250 678 640", "#2a201b", 32)
            + "".join(f'<rect x="{x - 24}" y="612" width="48" height="60" rx="12" fill="none" stroke="{GOLD}" stroke-width="11"/>' for x in (322, 678))
            + f'<path d="M250 428C400 404 600 404 750 428" fill="none" stroke="{GOLD}" stroke-width="8" stroke-dasharray="5 4"/>')


def quilted_bag(body, trim):
    shape = "M130 560C132 520 156 500 196 498L804 498C844 500 868 520 870 560L892 1010C894 1062 866 1086 820 1086L180 1086C134 1086 106 1062 108 1010Z"
    flap = "M122 560C124 516 150 494 196 492L804 492C850 494 876 516 878 560L880 760C876 830 800 846 720 850C600 860 400 860 280 850C200 846 124 830 120 760Z"
    chain = "M160 540C120 -60 880 -60 840 540"
    return (_shadow(500, 1092, 430)
            + f'<path d="{chain}" fill="none" stroke="#000" stroke-opacity=".6" stroke-width="34"/>'
            f'<path d="{chain}" fill="none" stroke="#171313" stroke-width="16"/>'
            f'<path d="{chain}" fill="none" stroke="{GOLD}" stroke-width="28" stroke-dasharray="26 13" stroke-linecap="butt"/>'
            f'<path d="{chain}" fill="none" stroke="#ffe6b8" stroke-width="6" stroke-dasharray="26 13"/>'
            + _panel(shape, trim, (100, 490, 800, 600)) + _panel(flap, body, (115, 485, 770, 380), .5)
            + _stitch("M140 560L142 752C150 806 210 818 290 826C410 836 590 836 710 826C790 818 850 806 858 752L860 560", "#f5f1ea")
            + f'<circle cx="160" cy="548" r="20" fill="none" stroke="{GOLD}" stroke-width="10"/><circle cx="840" cy="548" r="20" fill="none" stroke="{GOLD}" stroke-width="10"/>'
            f'<rect x="436" y="800" width="128" height="86" rx="18" fill="{GOLD}" stroke="#5b3d12" stroke-width="4"/>'
            '<rect x="452" y="814" width="96" height="58" rx="10" fill="none" stroke="#fff2d6" stroke-opacity=".7" stroke-width="4"/>'
            '<rect x="488" y="826" width="24" height="34" rx="8" fill="#5b3d12"/>')


def lounge_chair(body, insert):
    back = "M210 330C214 200 330 150 500 150C670 150 786 200 790 330C800 480 784 620 750 730L250 730C216 620 200 480 210 330Z"
    inner = "M286 350C290 262 380 230 500 230C620 230 710 262 714 350C720 480 708 600 684 700L316 700C292 600 280 480 286 350Z"
    seat = "M196 700C330 660 670 660 804 700C846 724 850 800 826 846C700 884 300 884 174 846C150 800 154 724 196 700Z"
    legs = "M250 850L176 1130L204 1130L320 862ZM750 850L824 1130L796 1130L680 862ZM400 868L384 1080L406 1080L440 868ZM600 868L616 1080L594 1080L560 868Z"
    return (_shadow(500, 1130, 380) + f'<path d="{legs}" fill="#9a6a35" stroke="#000" stroke-opacity=".5" stroke-width="4"/>'
            + _panel(back, body, (195, 140, 610, 600)) + _panel(inner, insert, (275, 220, 450, 490), .45)
            + _stitch("M262 700C232 580 226 470 234 346C240 236 360 188 500 188C640 188 760 236 766 346C774 470 768 580 738 700", "#f5f1ea")
            + _panel(seat, body, (150, 660, 700, 230)) + _stitch("M190 800C330 838 670 838 810 800", "#f5f1ea"))


def office_chair(body, insert):
    back = "M286 130C300 60 400 40 500 40C600 40 700 60 714 130C740 300 736 520 706 690L294 690C264 520 260 300 286 130Z"
    ribs = ""
    for n in range(5):
        y = 104 + n * 114
        rib = f"M344 {y + 12}C400 {y - 6} 600 {y - 6} 656 {y + 12}C666 {y + 40} 666 {y + 76} 656 {y + 100}C600 {y + 112} 400 {y + 112} 344 {y + 100}C334 {y + 76} 334 {y + 40} 344 {y + 12}Z"
        ribs += _panel(rib, insert, (330, y - 8, 340, 124), .45)
    seat = "M210 700C330 664 670 664 790 700C832 722 836 790 810 832C700 866 300 866 190 832C164 790 168 722 210 700Z"
    wheels = "".join(f'<circle cx="{x}" cy="{y}" r="23" fill="#17171a" stroke="#77777d" stroke-width="7"/>' for x, y in ((190, 1122), (350, 1150), (650, 1150), (810, 1122)))
    arm = _tube("M250 780C120 780 130 700 136 560", "#b9bac0", 22) + _tube("M750 780C880 780 870 700 864 560", "#b9bac0", 22)
    pads = _panel("M96 530C96 506 256 506 256 530L256 556C256 576 96 576 96 556Z", body, (90, 505, 170, 75), .3)
    pads += _panel("M744 530C744 506 904 506 904 530L904 556C904 576 744 576 744 556Z", body, (740, 505, 170, 75), .3)
    return (_shadow(500, 1160, 400) + _tube("M500 850V1040", "#8d8e94", 48)
            + _tube("M500 1030L190 1096M500 1030L810 1096M500 1030L350 1126M500 1030L650 1126", "#b9bac0", 26) + wheels + arm
            + _panel(back, body, (255, 35, 490, 660)) + ribs
            + _panel(seat, body, (160, 660, 680, 210)) + _stitch("M206 790C340 824 660 824 794 790", "#f5f1ea") + pads)


def rolls(fabrics):
    """Three rolls of fabric in a stack, seen from the end."""
    out = _shadow(500, 905, 440)
    places = ((40, 610), (110, 350), (75, 90))
    for fabric, (x, y) in zip(fabrics, places):
        body = f"M{x + 120} {y}L{x + 800} {y}C{x + 880} {y} {x + 880} {y + 280} {x + 800} {y + 280}L{x + 120} {y + 280}Z"
        end = f"M{x + 120} {y}C{x + 20} {y} {x + 20} {y + 280} {x + 120} {y + 280}C{x + 220} {y + 280} {x + 220} {y} {x + 120} {y}Z"
        spiral = "".join(f'<ellipse cx="{x + 120}" cy="{y + 140}" rx="{75 * n / 5:.0f}" ry="{140 * n / 5:.0f}" fill="none" stroke="#000" stroke-opacity=".38" stroke-width="3"/>' for n in (2, 3, 4))
        out += (_panel(body, fabric, (x + 110, y - 5, 780, 290), .6) + _panel(end, fabric, (x + 30, y - 5, 180, 290), .35) + spiral
                + f'<ellipse cx="{x + 120}" cy="{y + 140}" rx="20" ry="38" fill="#c79a62" stroke="#5b3d12" stroke-width="4"/>'
                f'<ellipse cx="{x + 120}" cy="{y + 140}" rx="11" ry="25" fill="#1a120a"/>')
    return out


def backpack(body, trim):
    shape = "M210 430C214 230 340 160 500 160C660 160 786 230 790 430L812 990C814 1060 780 1094 716 1094L284 1094C220 1094 186 1060 188 990Z"
    flap = "M206 440C212 232 340 156 500 156C660 156 788 232 794 440L798 560C792 640 700 664 500 664C300 664 208 640 202 560Z"
    pocket = "M282 740C400 726 600 726 718 740L730 966C730 1010 712 1026 672 1026L328 1026C288 1026 270 1010 270 966Z"
    strap = "M{0} 560L{1} 560L{1} 830C{1} 850 {0} 850 {0} 830Z"
    side = ("M190 760C140 770 126 800 126 860L132 980C136 1030 160 1046 200 1046Z", "M810 760C860 770 874 800 874 860L868 980C864 1030 840 1046 800 1046Z")
    return (_shadow(500, 1100, 380) + _tube("M410 176C404 50 596 50 590 176", "#241c18", 28)
            + _panel(side[0], trim, (120, 755, 90, 300), .4) + _panel(side[1], trim, (790, 755, 90, 300), .4)
            + _panel(shape, body, (180, 155, 640, 945)) + _panel(pocket, trim, (265, 725, 470, 305), .45)
            + _stitch("M300 770C410 756 590 756 700 770", "#f5f1ea") + _panel(flap, body, (195, 150, 610, 520), .5)
            + _stitch("M226 552C236 612 320 638 500 638C680 638 764 612 774 552", "#f5f1ea")
            + "".join(_panel(strap.format(x, x + 56), trim, (x, 560, 56, 290), .25)
                      + f'<rect x="{x - 8}" y="712" width="72" height="54" rx="9" fill="none" stroke="{GOLD}" stroke-width="10"/><path d="M{x + 28} 716V756" stroke="{GOLD}" stroke-width="7"/>' for x in (322, 622)))


def sofa(body, pillows):
    """Drawn wide (about 1640 x 800), so it can run off the edge of the page."""
    out = _shadow(820, 800, 800) + '<path d="M150 700L166 800H190L204 700ZM1436 700L1450 800H1474L1490 700Z" fill="#8a5f1f"/>'
    out += _panel("M130 150C160 60 300 40 820 40C1340 40 1480 60 1510 150L1520 600L120 600Z", body, (110, 30, 1420, 580))
    for x in (190, 820):
        out += _panel(f"M{x + 14} 130C{x + 120} 96 {x + 510} 96 {x + 616} 130C{x + 640} 260 {x + 640} 380 {x + 624} 480L{x + 6} 480C{x - 10} 380 {x - 10} 260 {x + 14} 130Z", body, (x - 10, 95, 650, 390), .5)
    out += _panel("M170 560L1470 560L1470 720C1460 736 180 736 170 720Z", body, (165, 555, 1310, 185))
    for x in (196, 820):
        out += _panel(f"M{x + 10} 440C{x + 140} 414 {x + 480} 414 {x + 614} 440C{x + 634} 480 {x + 634} 548 {x + 618} 586C{x + 480} 604 {x + 140} 604 {x + 6} 586C{x - 10} 548 {x - 10} 480 {x + 10} 440Z", body, (x - 10, 412, 650, 195), .5)
    for n, (photo, x, turn) in enumerate(pillows):
        out += _place(_panel("M20 20C100 44 200 44 280 20C258 100 258 200 280 280C200 256 100 256 20 280C42 200 42 100 20 20Z", photo, (15, 15, 270, 270), .5), f"translate({x} 176) rotate({turn} 150 150)")
    for x in (40, 1430):
        out += _panel(f"M{x} 330C{x + 2} 250 {x + 168} 250 {x + 170} 330C{x + 182} 480 {x + 180} 620 {x + 172} 726C{x + 160} 742 {x + 10} 742 {x - 2} 726C{x - 10} 620 {x - 12} 480 {x} 330Z", body, (x - 12, 262, 194, 480), .55)
    return out


# Left edge, right edge and floor line of each drawing, for standing it in a scene
EDGES = {car_seat: (130, 870, 1166), lounge_chair: (165, 835, 1130), office_chair: (90, 910, 1172), armchair: (80, 920, 1075),
         tote: (100, 900, 1136), duffel: (110, 890, 1026), quilted_bag: (108, 892, 1086), backpack: (126, 874, 1094)}


def _stand(draw, args, centre, floor, width):
    left, right, bottom = EDGES[draw]
    s = width / (right - left)
    return _place(draw(*args), f"translate({centre - s * (left + right) / 2:.1f} {floor - s * bottom:.1f}) scale({s:.3f})")


def scene(sofa_photo, pillows, front):
    """A sofa with three products in front. front: (drawing, materials, centre, floor, width), back to front."""
    return (_place(sofa(sofa_photo, [(pillows[0], 250, -8), (pillows[1], 1070, 9)]), "translate(-172 10) scale(.82)")
            + "".join(_stand(*item) for item in front))


# Colour theme: the light behind each drawing
GLOW = {"full-range": "#7a5528", "mayur-08": "#7a2029", "mayur-nappa-2": "#1c7a72", "mayur-sakka-08": "#6f2a5c",
        "mayur-sakka-pro": "#8a4a22", "mayur-kabbo": "#4f6a3a", "mayur-turkish": "#3d6488", "sherpa": "#8a6a3c",
        "nappa-stanley": "#a3481c", "embroidered-leatherette": "#6a6d78", "car-matting": "#5a4038",
        "car-furnishing-fabrics": "#54356f", "bus-fabric": "#2b4a94"}

DEFS = ('<defs><filter id="soft" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="17"/></filter>'
        '<filter id="fine" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="4"/></filter>'
        '<linearGradient id="side"><stop offset="0" stop-color="#000" stop-opacity=".5"/><stop offset=".28" stop-color="#fff" stop-opacity=".07"/>'
        '<stop offset=".6" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".55"/></linearGradient>'
        '<linearGradient id="top" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".1"/><stop offset=".4" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset="1" stop-color="#000" stop-opacity=".38"/></linearGradient>'
        '<linearGradient id="floor" x2="0" y2="1"><stop offset="0" stop-color="#0b0b0d" stop-opacity="0"/>'
        '<stop offset=".2" stop-color="#0b0b0d" stop-opacity=".85"/><stop offset="1" stop-color="#0b0b0d"/></linearGradient></defs>')


def drawing(slug, photo_url):
    """Cover artwork as a full A4 page. photo_url("Range", "code") finds a photo."""
    find = lambda name, code: (photo_url(name, code), TILE.get(name))
    m, e, s = "Mayur 0.8", "Embroidered Leatherette", "Stanley"
    n2, sk, pu, k, tl = "Mayur Nappa 2.0", "Mayur Sakka 0.8", "Mayur Sakka Pro 0.9", "Mayur Kabbo 0.95", "Mayur Turkish Leather"
    if slug == "full-range":
        art = scene(find(m, "M-23"), (find(e, "Design 3"), find(m, "M-27")), [
            (lounge_chair, (find(n2, "10"), find(n2, "10")), 500, 1010, 390),
            (car_seat, (find(m, "M-10"), find(e, "Design 5")), 90, 1135, 400),
            (tote, (find(m, "M-12"), find(m, "M-10"), "#2a201c"), 900, 1130, 390)])
    elif slug == "mayur-08":
        art = scene(find(m, "M-12"), (find(m, "M-24"), find(m, "M-10")), [
            (tote, (find(m, "M-24"), find(m, "M-10"), "#2a201c"), 505, 1130, 330),
            (office_chair, (find(m, "M-10"), find(m, "M-22")), 90, 1130, 440),
            (car_seat, (find(m, "M-27"), find(m, "M-20")), 910, 1135, 420)])
    elif slug == "mayur-nappa-2":
        art = scene(find(n2, "2"), (find(n2, "10"), find(n2, "3")), [
            (car_seat, (find(n2, "11"), find(n2, "3")), 500, 1040, 390),
            (lounge_chair, (find(n2, "10"), find(n2, "10")), 90, 1135, 420),
            (tote, (find(n2, "7"), find(n2, "11"), "#3a2119"), 905, 1130, 400)])
    elif slug == "mayur-sakka-08":
        art = scene(find(sk, "9"), (find(sk, "7"), find(sk, "1P")), [
            (lounge_chair, (find(sk, "7"), find(sk, "7")), 500, 1020, 390),
            (quilted_bag, (find(sk, "1P"), find(sk, "3"),), 90, 1125, 400),
            (car_seat, (find(sk, "2"), find(sk, "9")), 910, 1135, 410)])
    elif slug == "mayur-sakka-pro":
        art = scene(find(pu, "M-7"), (find(pu, "M-6"), find(pu, "M-3")), [
            (backpack, (find(pu, "M-1"), find(pu, "M-13")), 500, 1080, 330),
            (car_seat, (find(pu, "M-3"), find(pu, "M-6")), 90, 1135, 420),
            (armchair, (find(pu, "M-11"), find(pu, "M-12")), 900, 1135, 450)])
    elif slug == "mayur-kabbo":
        art = scene(find(k, "K-10"), (find(k, "K-1"), find(k, "K-5")), [
            (lounge_chair, (find(k, "K-1"), find(k, "K-1")), 500, 1020, 390),
            (car_seat, (find(k, "K-5"), find(k, "K-3")), 90, 1135, 410),
            (duffel, (find(k, "K-9"), find(k, "K-7")), 895, 1125, 450)])
    elif slug == "mayur-turkish":
        art = scene(find(tl, "Creta Ivory"), (find(tl, "XUV Cherry"), find(tl, "Tan")), [
            (car_seat, (find(tl, "Black"), find(tl, "XUV Cherry Perforated")), 500, 1130, 440),
            (armchair, (find(tl, "XUV Cherry"), find(tl, "XUV Cherry")), 70, 1100, 400),
            (tote, (find(tl, "Tan"), find(tl, "Black"), "#2a201c"), 930, 1115, 350)])
    elif slug == "sherpa":
        h = "Polynova Sherpa"
        art = scene(find(h, "Coffee"), (find(h, "Tan"), find(h, "Beige")), [
            (car_seat, (find(h, "Black"), find(h, "Tan")), 500, 1040, 390),
            (backpack, (find(h, "Tan"), find(h, "Coffee")), 90, 1130, 370),
            (lounge_chair, (find(h, "Beige"), find(h, "Beige")), 905, 1135, 420)])
    elif slug == "nappa-stanley":
        n, c = "Polynova Nappa", "Coventry"
        art = scene(find(s, "ST-2"), (find(c, "Blue"), find(n, "N-2")), [
            (tote, (find(c, "Red"), find(s, "ST-8"), "#2a201c"), 505, 1100, 340),
            (armchair, (find(c, "Blue"), find(c, "Blue")), 90, 1135, 450),
            (car_seat, (find(s, "ST-8"), find(s, "ST-11")), 910, 1135, 410)])
    elif slug == "embroidered-leatherette":
        d = lambda number: find(e, f"Design {number}")
        art = scene(d(1), (d(3), d(5)), [
            (lounge_chair, (find(m, "M-12"), d(3)), 500, 1020, 390),
            (car_seat, (find(m, "M-10"), d(5)), 90, 1135, 420),
            (quilted_bag, (d(4), find(m, "M-10")), 900, 1125, 420)])
    elif slug == "car-matting":
        art = (mat(find("Matting", "Black Barfi"), "translate(330 60) rotate(9 400 500) scale(.86)", "#050505")
               + mat(find("Matting", "Tan Barfi"), "translate(0 190) rotate(-7 400 500) scale(.92)", "#2a1a12"))
    elif slug == "car-furnishing-fabrics":
        v, q = "Velvet", "Turkish Print Suede"
        art = scene(find(v, "V-6"), (find(q, FIRST), find(v, "VQ-4")), [
            (lounge_chair, (find(v, "V-3"), find(v, "VQ-3")), 520, 1020, 380),
            (armchair, (find(v, "V-4"), find(v, "VQ-4")), 100, 1135, 470),
            (armchair, (find(v, "V-3"), find(v, "VQ-5")), 900, 1135, 450)])
    elif slug == "bus-fabric":
        art = (_place(bus_seat(find(m, "M-27"), find("Bus Fabric", "Design 2")), "translate(400 60) scale(.8)")
               + _place(bus_seat(find(m, "M-27"), find("Bus Fabric", "Design 2")), "translate(-150 110) scale(.9)"))
    else:
        raise KeyError(f"No cover drawing for {slug}")
    glow = GLOW[slug]
    return (f'<svg viewBox="0 0 2100 2970" style="display:block;width:100vw;height:100vh">{DEFS}'
            f'<radialGradient id="glow" cx=".5" cy=".46" r=".62"><stop offset="0" stop-color="{glow}"/>'
            f'<stop offset="1" stop-color="#0b0b0d"/></radialGradient><rect width="2100" height="2970" fill="url(#glow)"/>'
            f'<svg x="150" y="400" width="1800" height="1880" viewBox="-60 -20 1120 1240" overflow="visible">{art}</svg>'
            '<rect y="2180" width="2100" height="790" fill="url(#floor)"/></svg>')
