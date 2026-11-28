"""Original layered landscape, rendered deterministically on the CPU."""

import math
import random
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFilter
from .core import require
from .media_studio import render, validate_args as common
from .motion import font, keys

W, H = 1280, 720
PALETTE = {
    "dusk": ((25, 30, 65), (228, 142, 111), (250, 203, 145)),
    "dawn": ((32, 60, 95), (224, 161, 139), (255, 222, 170)),
}


def validate_args(op, a):
    require(
        a.keys()
        <= {"name", "fps", "seconds", "format", "grade", "wind", "travel", "encoder"},
        "invalid scene controls",
    )
    common(op, {k: v for k, v in a.items() if k not in ("grade", "wind", "travel")})
    require(a.get("grade", "dusk") in PALETTE, "unknown color grade")
    require(
        all(
            type(a.get(k, 0)) in (int, float) and 0 <= a.get(k, 0) <= limit
            for k, limit in (("wind", 3), ("travel", 1000))
        ),
        "invalid camera travel or wind",
    )


@lru_cache(maxsize=2)
def sky(grade):
    top, horizon, gold = PALETTE[grade]
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        k = min(1, y / 515) ** 1.14
        d.line(
            (0, y, W, y),
            fill=tuple(round(b * (1 - k) + e * k) for b, e in zip(top, horizon)),
        )
    rng = random.Random(881)
    for _ in range(145):
        x, y = rng.randrange(W), rng.randrange(300)
        if rng.random() > y / 310:
            d.point((x, y), fill="#b1b2c6")
    glow = Image.new("RGBA", (W // 2, H // 2))
    g = ImageDraw.Draw(glow)
    for radius in range(82, 6, -2):
        g.ellipse(
            (461 - radius, 142 - radius, 461 + radius, 142 + radius),
            fill=(*gold, round(115 * (1 - radius / 83) ** 2)),
        )
    glow = glow.filter(ImageFilter.GaussianBlur(3)).resize(
        (W, H), Image.Resampling.BILINEAR
    )
    im.paste(glow, mask=glow.getchannel("A"))
    d.ellipse((894, 255, 950, 311), fill=gold)
    return im


@lru_cache(maxsize=8)
def ridge(layer):
    rng = random.Random(775 + layer)
    span = 2450
    detail = [rng.uniform(-1, 1) for _ in range(span // 28 + 2)]
    pts = []
    for x in range(0, span, 4):
        q = x / 28
        i = int(q)
        k = q - i
        k = k * k * (3 - 2 * k)
        n = detail[i] * (1 - k) + detail[i + 1] * k
        height = (
            345
            + layer * 53
            + (33 + layer * 3) * math.sin(x / (115 + layer * 7) + layer)
            + 23 * math.cos(x / 67 + layer * 0.8)
            + n * (9 + layer)
        )
        pts.append((x, int(height)))
    return pts


@lru_cache(maxsize=1)
def dust():
    r = random.Random(902)
    return [
        (r.randrange(W), r.randrange(H), r.uniform(0.2, 1), r.uniform(0, 6.28))
        for _ in range(84)
    ]


def frame(t, u, a):
    grade = a.get("grade", "dusk")
    travel = a.get("travel", 480)
    wind = a.get("wind", 1)
    pan = keys([(0, 0), (0.32, 0.22), (0.77, 0.79), (1, 1)], u) * travel
    im = sky(grade).copy()
    d = ImageDraw.Draw(im, "RGBA")
    for j in range(5):
        x = int((j * 360 - t * wind * 3 - pan * 0.06) % (W + 380)) - 190
        y = 171 + 22 * j
        d.ellipse((x - 145, y, x + 145, y + 5 + j), fill=(238, 185, 171, 26))
    for j, color in enumerate(
        ("#9e8994", "#86768b", "#665e79", "#494963", "#323a50", "#222e41")
    ):
        offset = int(pan * (0.08 + j * 0.122))
        points = [(x - offset, y) for x, y in ridge(j) if -8 <= x - offset <= W + 8]
        d.polygon([(-8, H), *points, (W + 8, H)], fill=color)
        if j == 1:
            for n in range(4):
                x = int(930 + n * 47 - pan * 0.13)
                d.polygon(
                    [(x, 288), (x - 100, 478), (x - 166, 478)],
                    fill=(250, 199, 147, 15 - n * 2),
                )
        if j == 3:
            # A remote listening array is silhouetted between terrain layers.
            for n in range(4):
                x = int(595 + n * 138 - pan * 0.47)
                y = 482 + int(12 * math.sin(n))
                d.polygon(
                    [(x - 8, y + 54), (x + 10, y + 54), (x + 4, y - 32)], fill="#364156"
                )
                d.pieslice((x - 38, y - 64, x + 39, y - 10), 4, 169, fill="#414458")
                d.line((x - 4, y - 30, x + 19, y - 67), fill="#434a60", width=2)
                d.ellipse((x + 17, y - 69, x + 20, y - 66), fill="#ffca8d")
    for x, y, z, phase in dust():
        px = (x - t * (5 + wind * 10) * z - pan * 0.5 * z) % W
        py = (y + 9 * math.sin(t * 0.4 + phase)) % H
        if py > 355:
            d.ellipse(
                (px, py, px + 1 + z, py + 1 + z), fill=(237, 203, 163, int(95 * z))
            )
    d.rectangle((0, 0, W, 38), fill="#111a28")
    d.rectangle((0, H - 38, W, H), fill="#111a28")
    if a.get("title_card", True) and (u < 0.22 or u > 0.88):
        opacity = int(
            245 * min(1, u / 0.035, (0.22 - u) / 0.04)
            if u < 0.22
            else 240 * min(1, (u - 0.88) / 0.04)
        )
        d.text(
            (56, 567),
            "Listening valley" if u < 0.22 else "After the last signal",
            font=font(39),
            fill=(249, 230, 204, max(0, opacity)),
        )
    return im


def perform(p, op, a, check, emit):
    return render(p, op, a, check, frame, (W, H))
