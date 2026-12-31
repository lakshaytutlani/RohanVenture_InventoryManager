"""Draws the Car Matting cover: two mats made from the real matting photos.
Every other cover is a photograph, see cover_photos.py."""

from itertools import count

_ids = count()

DEFS = ('<defs><filter id="soft" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="17"/></filter>'
        '<filter id="fine" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="4"/></filter>'
        '<linearGradient id="side"><stop offset="0" stop-color="#000" stop-opacity=".5"/><stop offset=".28" stop-color="#fff" stop-opacity=".07"/>'
        '<stop offset=".6" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".55"/></linearGradient>'
        '<linearGradient id="top" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".1"/><stop offset=".4" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset="1" stop-color="#000" stop-opacity=".38"/></linearGradient>'
        '<linearGradient id="floor" x2="0" y2="1"><stop offset="0" stop-color="#0b0b0d" stop-opacity="0"/>'
        '<stop offset=".2" stop-color="#0b0b0d" stop-opacity=".85"/><stop offset="1" stop-color="#0b0b0d"/></linearGradient></defs>')


def _panel(path, photo, box):
    """The mat's surface: the photo, rounded with soft light and shade."""
    x, y, w, h = box
    k = f"p{next(_ids)}"
    area = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#%s)"/>'
    return (f'<clipPath id="{k}"><path d="{path}"/></clipPath><g clip-path="url(#{k})">'
            f'<image href="{photo}" x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid slice"/>'
            + area % "side" + area % "top"
            + f'<path d="{path}" fill="none" stroke="#000" stroke-opacity=".3" stroke-width="52" filter="url(#soft)"/>'
            f'<path d="{path}" fill="none" stroke="#fff" stroke-opacity=".14" stroke-width="6" filter="url(#fine)"/></g>')


def mat(photo, transform, edge="#111"):
    shape = ("M150 90C260 60 520 52 640 70C690 78 706 110 706 160L720 330C730 372 770 384 772 430L778 900"
             "C778 950 750 972 700 974L170 974C120 972 96 950 96 900L104 160C106 116 118 98 150 90Z")
    return (f'<g transform="{transform}"><path d="{shape}" fill="#000" opacity=".7" transform="translate(16 26)" filter="url(#soft)"/>'
            + _panel(shape, photo, (80, 40, 710, 950))
            + f'<path d="{shape}" fill="none" stroke="{edge}" stroke-width="24"/>'
            f'<path d="{shape}" fill="none" stroke="#f5f1ea" stroke-opacity=".55" stroke-width="2.5" stroke-dasharray="10 7"/></g>')


def car_mats(photo_url):
    """The cover as a full A4 page. photo_url("Range", "code") finds a photo."""
    art = (mat(photo_url("Matting", "Black Barfi"), "translate(330 60) rotate(9 400 500) scale(.86)", "#050505")
           + mat(photo_url("Matting", "Tan Barfi"), "translate(0 190) rotate(-7 400 500) scale(.92)", "#2a1a12"))
    return (f'<svg viewBox="0 0 2100 2970" style="display:block;width:100vw;height:100vh">{DEFS}'
            '<radialGradient id="glow" cx=".5" cy=".46" r=".62"><stop offset="0" stop-color="#5a4038"/>'
            '<stop offset="1" stop-color="#0b0b0d"/></radialGradient><rect width="2100" height="2970" fill="url(#glow)"/>'
            f'<svg x="150" y="400" width="1800" height="1880" viewBox="-60 -20 1120 1240" overflow="visible">{art}</svg>'
            '<rect y="2180" width="2100" height="790" fill="url(#floor)"/></svg>')
