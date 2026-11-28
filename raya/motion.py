"""Original two-link character rig. Coordinates are in a 960 × 540 stage."""

from functools import lru_cache
import math
from PIL import Image, ImageDraw, ImageFont

INK = "#112332"
LIGHT = "#fff2ce"
TEAL = "#5ee4cc"
ORANGE = "#ff9361"


@lru_cache(maxsize=24)
def font(size):
    for name in ("DejaVuSans.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def lerp(a, b, t):
    return a + (b - a) * t


def keys(track, t):
    for (a, v), (b, w) in zip(track, track[1:]):
        if t <= b:
            u = min(1, max(0, (t - a) / (b - a)))
            return lerp(v, w, u * u * (3 - 2 * u))
    return track[-1][1]


def bend(origin, end, length, side):
    dx, dy = end[0] - origin[0], end[1] - origin[1]
    d = max(0.01, math.hypot(dx, dy))
    offset = math.sqrt(max(0, length * length - d * d / 4)) * side
    return (
        (origin[0] + end[0]) / 2 - offset * dy / d,
        (origin[1] + end[1]) / 2 + offset * dx / d,
    )


@lru_cache(maxsize=1)
def workshop():
    im = Image.new("RGB", (960, 540))
    d = ImageDraw.Draw(im)
    for y in range(540):
        k = y / 540
        d.line(
            (0, y, 960, y), fill=(int(12 + 13 * k), int(29 + 23 * k), int(43 + 19 * k))
        )
    for x in range(24, 960, 46):
        d.line((x, 75, x, 413), fill="#28424b")
    for x in (88, 310, 532, 754):
        d.rounded_rectangle(
            (x, 138, x + 142, 299), 12, fill="#284a55", outline="#4e7779", width=2
        )
        for k in range(5):
            d.line(
                (x + 8, 283 - k * 13, x + 133, 229 - k * 13), fill="#395c69", width=3
            )
    d.rectangle((0, 414, 960, 540), fill="#142c39")
    d.line((0, 415, 960, 415), fill="#82b5ac", width=3)
    for x in range(-400, 1400, 74):
        d.line((480 + (x - 480) * 0.7, 416, x, 540), fill="#304956")
    return im


def draw_rig(
    d, x, floor, t, travel, reach, expression, scale=1, *, pose="stand", accent=TEAL
):
    def coord(dx, dy):
        return (x + dx * scale, floor + dy * scale)

    phase = t * math.tau * 1.15
    bob = abs(math.sin(phase)) * 5 * travel
    hip = coord(-20 if pose == "sit" else 0, (-48 if pose == "sit" else -74) + bob)
    shoulder = coord(
        (-16 if pose == "sit" else 5) + 9 * reach,
        (-99 if pose == "sit" else -124) + bob,
    )

    def limb(start, end, length, width, color, side):
        knee = bend(start, end, length * scale, side)
        d.line(
            (start, knee, end), fill=INK, width=int((width + 4) * scale), joint="curve"
        )
        d.line(
            (start, knee, end),
            fill=color,
            width=max(1, int(width * scale)),
            joint="curve",
        )
        r = width * scale / 2
        d.ellipse((knee[0] - r, knee[1] - r, knee[0] + r, knee[1] + r), fill=color)

    for side in (-1, 1):
        foot = coord(
            side * (12 + 21 * math.sin(phase) * travel),
            -max(0, side * math.cos(phase)) * 17 * travel,
        )
        limb(hip, foot, 43, 9, "#7daaa9" if side < 0 else LIGHT, -1)
        d.line(
            (foot, (foot[0] + 12 * scale, foot[1])), fill=ORANGE, width=int(8 * scale)
        )
    d.line((hip, shoulder), fill=accent, width=int(19 * scale))
    end = coord(19 + 39 * reach + 12 * math.sin(phase) * travel, -76 - 38 * reach + bob)
    limb(
        shoulder,
        coord(-17 - 12 * math.sin(phase) * travel, -84 + bob),
        28,
        7,
        "#85afad",
        1,
    )
    limb(shoulder, end, 34, 8, LIGHT, -1)
    cx, cy = coord(
        (-12 if pose == "sit" else 7) + 10 * reach,
        (-124 if pose == "sit" else -148) + bob,
    )
    d.ellipse(
        (cx - 22 * scale, cy - 22 * scale, cx + 22 * scale, cy + 22 * scale),
        fill=LIGHT,
        outline=INK,
        width=3,
    )
    d.rounded_rectangle(
        (cx - 8 * scale, cy - 9 * scale, cx + 21 * scale, cy + 4 * scale), 4, fill=INK
    )
    d.line(
        (
            cx + 6 * scale,
            cy - 4 * scale,
            cx + 15 * scale,
            cy - (2 if expression else 5) * scale,
        ),
        fill=TEAL,
        width=3,
    )
    return end


def stick_frame(t, u, a):
    im = workshop().copy()
    d = ImageDraw.Draw(im)
    path = a.get(
        "keyframes", [[0, 0.16], [0.39, 0.52], [0.56, 0.52], [0.85, 0.76], [1, 0.76]]
    )
    x = keys(path, u) * 960
    moving = min(
        1, abs(keys(path, min(1, u + 0.002)) - keys(path, max(0, u - 0.002))) * 1000
    )
    reach = keys([(0, 0), (0.36, 0), (0.48, 1), (0.82, 1), (0.92, 0), (1, 0)], u)
    d.ellipse((x - 48, 406, x + 48, 422), fill="#0b1e29")
    hand = draw_rig(d, x, 410, t, moving, reach, u > 0.42)
    bx, by = (
        hand
        if 0.48 <= u < 0.86
        else (
            (path[1][1] * 960 + 56, 296) if u < 0.48 else (path[-1][1] * 960 + 55, 296)
        )
    )
    for px in (path[1][1] * 960 + 56, path[-1][1] * 960 + 55):
        d.rectangle((px - 15, 311, px + 15, 413), fill="#4b6870")
        d.line((px - 21, 310, px + 21, 310), fill=TEAL, width=4)
    d.ellipse(
        (bx - 11, by - 11, bx + 11, by + 11), fill="#ffc66d", outline="#fff3c9", width=3
    )
    zoom = 1 + a.get("zoom", 0.08) * math.sin(math.pi * u) ** 2
    if zoom > 1:
        w, h = 960 / zoom, 540 / zoom
        l = (960 - w) * x / 960
        top = (540 - h) * 0.64
        im = im.crop((int(l), int(top), int(l + w), int(top + h))).resize(
            (960, 540), Image.Resampling.BILINEAR
        )
    d = ImageDraw.Draw(im)
    d.text((30, 25), "THE SIGNAL KEEPER", font=font(30), fill=LIGHT)
    d.text((32, 67), "THE RELAY WORKSHOP", font=font(14), fill=TEAL)
    d.text(
        (30, 481),
        (
            "Approach"
            if u < 0.39
            else "Retrieve"
            if u < 0.56
            else "Carry"
            if u < 0.86
            else "Dock"
        ),
        font=font(23),
        fill=LIGHT,
    )
    d.rectangle((30, 521, 30 + 900 * u, 523), fill=ORANGE)
    return im
