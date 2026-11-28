"""Finite reviewed chart specifications rendered locally to PNG or PDF."""

import io, math
from .core import require, identifier, text_field
from .files import publish
from .motion import font

EXAMPLE = dict(
    name="grafik",
    kind="bar",
    title="Ölçümler",
    x="Örnek",
    y="Değer",
    labels=["A", "B", "C"],
    values=[7, 12, 3],
    format="png",
)


def validate_args(op, a):
    require(
        set(a) == set(EXAMPLE)
        and a["kind"] in ("bar", "line", "pie", "scatter")
        and a["format"] in ("png", "pdf"),
        "Geçersiz grafik biçimi",
    )
    identifier(a["name"], "name")
    for k in ("title", "x", "y"):
        text_field(a[k], k, 64)
    vals = a["values"]
    require(
        isinstance(vals, list)
        and 1 <= len(vals) <= 32
        and isinstance(a["labels"], list)
        and len(a["labels"]) == len(vals),
        "1–32 örnek gerekli",
    )
    for value in a["labels"]:
        text_field(value, "label", 32)
    nums = vals
    if a["kind"] == "scatter":
        require(
            all(isinstance(v, list) and len(v) == 2 for v in vals),
            "Dağılım için x,y çiftleri gerekli",
        )
        nums = [n for v in vals for n in v]
    require(
        all(type(n) in (int, float) and abs(n) <= 1e12 for n in nums),
        "Sonlu sayılar gerekli",
    )
    if a["kind"] == "pie":
        require(
            min(nums) >= 0 and sum(nums) > 0,
            "Pasta dilimleri negatif olamaz ve toplam pozitif olmalı",
        )


def render(a):
    from PIL import Image, ImageDraw

    validate_args("chart-export", a)
    colors = ["#026b78", "#ac4925", "#624398", "#598020", "#9b385e", "#2364aa"]
    values = a["values"]
    labels = a["labels"]
    im = Image.new("RGB", (1100, max(610, len(labels) * 28 + 120)), "white")
    d = ImageDraw.Draw(im)
    d.text((35, 25), a["title"], font=font(30), fill="#172f36")
    if a["kind"] == "pie":
        pos = -90
        for i, v in enumerate(values):
            end = pos + 360 * v / sum(values)
            if v:
                d.pieslice((135, 95, 585, 545), pos, end, fill=colors[i % len(colors)])
            pos = end
    else:
        points = values if a["kind"] == "scatter" else list(enumerate(values, 1))
        xs, ys = zip(*points)
        lo = min(0, min(ys))
        hi = max(0, max(ys))
        span = hi - lo or 1

        def y(v):
            return 450 - 310 * (v - lo) / span

        def x(v):
            return 110 + 535 * (v - min(xs) + 0.5) / (max(xs) - min(xs) + 1)

        d.line((85, 105, 85, 450, 680, 450), fill="black", width=2)
        d.line((85, y(0), 680, y(0)), fill="#52646a")
        for j in range(5):
            n = lo + span * j / 4
            d.text((10, y(n) - 6), f"{n:.3g}", font=font(13), fill="black")
        coords = [(x(u), y(v)) for u, v in points]
        if a["kind"] == "line" and len(coords) > 1:
            d.line(coords, fill=colors[0], width=3)
        for i, ((u, v), (px, py)) in enumerate(zip(points, coords)):
            if a["kind"] == "bar":
                w = min(22, 185 / len(values))
                d.rectangle(
                    (px - w, min(y(0), py), px + w, max(y(0), py)), fill=colors[i % 6]
                )
            else:
                d.ellipse((px - 4, py - 4, px + 4, py + 4), fill=colors[i % 6])
            if len(values) <= 12:
                d.text(
                    (px, 465),
                    f"{u:g}" if a["kind"] == "scatter" else labels[i][:9],
                    anchor="mt",
                    font=font(13),
                    fill="black",
                )
        d.text((90, 75), a["y"], font=font(16), fill="black")
        d.text((350, 505), a["x"], font=font(16), fill="black")
    for i, (label, value) in enumerate(zip(labels, values)):
        top = 86 + 28 * i
        d.rectangle((710, top, 724, top + 14), fill=colors[i % 6])
        d.text((735, top - 3), f"{label}   {value}", font=font(16), fill="black")
    return im


def perform(p, op, a, check, emit):
    check()
    image = render(a)
    data = io.BytesIO()
    image.save(data, a["format"].upper())
    return publish(p, a["name"] + "." + a["format"], data.getvalue(), check)
