"""Vertical procedural storyboards. Only local PCM WAV imports are accepted."""

import hashlib
import math
import re
import wave
from PIL import Image, ImageDraw
from .core import require, text_field
from .media_studio import render, validate_args as common
from .motion import font
from .storage import child

STORY = [
    {
        "seconds": 15,
        "title": "A moving shore",
        "caption": "Water writes a new edge in the sand.",
        "scene": "shore",
    },
    {
        "seconds": 15,
        "title": "A distant pull",
        "caption": "Above the waterline, the moon keeps time.",
        "scene": "orbit",
    },
    {
        "seconds": 15,
        "title": "Inside the harbor",
        "caption": "Each buoy carries the rhythm inland.",
        "scene": "harbor",
    },
    {
        "seconds": 15,
        "title": "Return tide",
        "caption": "The line recedes. The cycle continues.",
        "scene": "chart",
    },
]
PALETTES = [
    ("#0b2635", "#0f6472", "#59d7c2", "#ffb983"),
    ("#181e38", "#454568", "#afafda", "#ffd3a2"),
    ("#192f37", "#296167", "#abd1ab", "#f59465"),
    ("#182b43", "#285071", "#88ced4", "#ffbf82"),
]


def validate_args(op, a):
    require(
        a.keys() <= {"name", "seconds", "format", "fps", "story", "audio", "encoder"},
        "unexpected storyboard fields",
    )
    common(op, {k: v for k, v in a.items() if k not in ("story", "audio")})
    require(a["format"] == "mp4", "vertical export requires MP4")
    scenes = a.get("story", STORY)
    require(isinstance(scenes, list) and 1 <= len(scenes) <= 12, "invalid storyboard")
    for s in scenes:
        require(
            isinstance(s, dict)
            and s.keys() == {"seconds", "title", "caption", "scene"}
            and s["scene"] in ("shore", "orbit", "harbor", "chart"),
            "invalid scene",
        )
        require(
            type(s["seconds"]) is int and 1 <= s["seconds"] <= 60,
            "invalid scene timing",
        )
        text_field(s["title"], "title", 48)
        text_field(s["caption"], "caption", 120)
    require(
        sum(s["seconds"] for s in scenes) == a["seconds"],
        "scene durations must fill timeline",
    )
    if "audio" in a:
        au = a["audio"]
        require(
            isinstance(au, dict)
            and au.keys() == {"file", "sha256"}
            and re.fullmatch(r"[A-Za-z0-9_-]{1,64}\.wav", au["file"])
            and re.fullmatch(r"[0-9a-f]{64}", au["sha256"]),
            "choose a checksum-bound WAV from profile/imports",
        )


def paragraph(d, xy, text, size, width, color):
    words = text.split()
    lines = [""]
    f = font(size)
    for w in words:
        joined = (lines[-1] + " " + w).strip()
        if lines[-1] and d.textlength(joined, font=f) > width:
            lines.append(w)
        else:
            lines[-1] = joined
    d.multiline_text(xy, "\n".join(lines), font=f, fill=color, spacing=4)


def plate(
    i,
    s,
    t,
    *,
    heading="A pocket atlas of tides",
    series="FIELD NOTES   /   COAST",
    animated=False,
):
    kind = s["scene"]
    index = ("shore", "orbit", "harbor", "chart").index(kind)
    bg, deep, foam, sun = PALETTES[index]
    im = Image.new("RGB", (540, 960), bg)
    d = ImageDraw.Draw(im)
    for y in range(180, 674, 36):
        d.line((32, y, 508, y), fill=deep)
    if kind == "orbit":
        d.ellipse((109, 287, 431, 609), outline=deep, width=2)
        for j in range(5):
            angle = t * 0.42 - j * 0.07
            x = 270 + 161 * math.cos(angle)
            y = 448 + 161 * math.sin(angle)
            r = 19 if j == 0 else 3
            d.ellipse((x - r, y - r, x + r, y + r), fill=sun if j == 0 else foam)
        d.ellipse((209, 387, 331, 509), fill=deep, outline=foam, width=3)
    elif kind == "chart":
        points = [
            (
                x,
                450
                + 86 * math.sin(x / 76 + t * 0.35)
                + 20 * math.sin(x / 25 - t * 0.4),
            )
            for x in range(32, 510, 3)
        ]
        d.line(points, fill=foam, width=4)
        px, py = points[int(t * 12) % len(points)]
        d.line((px, 255, px, 630), fill=sun)
        d.ellipse((px - 7, py - 7, px + 7, py + 7), fill=sun)
    else:
        d.ellipse((305, 265, 409, 369), fill=sun)
        for band in range(12):
            pts = [
                (
                    x,
                    377
                    + band * 22
                    + math.sin(x / 74 + t * 0.54 + band * 0.43) * (14 + band * 0.8)
                    + 9 * math.sin(x / 43 - t * 0.35),
                )
                for x in range(-8, 554, 5)
            ]
            d.polygon([*pts, (554, 682), (-8, 682)], fill=deep if band % 2 == 0 else bg)
            d.line(pts, fill=foam, width=1)
        if kind == "harbor":
            for j in range(3):
                x = 100 + 144 * j
                y = 480 + 16 * math.sin(t * 0.54 + x / 74)
                d.polygon(
                    [(x - 14, y), (x + 14, y), (x + 7, y + 24), (x - 7, y + 24)],
                    fill=sun,
                )
                d.line((x, y, x, y - 44), fill=sun, width=3)
    d.rectangle((0, 0, 540, 146), fill=bg)
    d.text((32, 38), series, font=font(17), fill=foam)
    d.text((32, 73), heading, font=font(37), fill="#fff4da")
    d.rectangle((0, 682, 540, 960), fill=bg)
    d.text((32, 700), s["title"], font=font(30), fill=sun)
    caption = s["caption"]
    if animated:
        visible = (
            max(1, round(min(1, t / 0.42) * len(caption.split())))
            if i
            else len(caption.split())
        )
        caption = " ".join(caption.split()[:visible])
    paragraph(d, (32, 761), caption, 24, 473, "#fff4da")
    d.line((32, 910, 508, 910), fill=deep, width=3)
    d.line((32, 910, 32 + 476 * min(1, t / s["seconds"]), 910), fill=foam, width=3)
    return im


def frame(t, u, a):
    scenes = a.get("story", STORY)
    for i, s in enumerate(scenes):
        if t < s["seconds"] or i == len(scenes) - 1:
            im = plate(i, s, t)
            if i and t < 0.75:
                im = Image.blend(
                    plate(i - 1, scenes[i - 1], scenes[i - 1]["seconds"]), im, t / 0.75
                )
            return im
        t -= s["seconds"]


def audio_args(p, spec, tmp):
    path = child(child(p.directory, "imports", directory=True), spec["file"])
    require(
        path.is_file() and path.stat().st_size <= 32 * 1024 * 1024,
        "copy a PCM WAV of at most 32 MiB into profile/imports",
    )
    import io

    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == spec["sha256"], "audio import changed")
    with wave.open(io.BytesIO(raw), "rb") as wav:
        ch, rate = wav.getnchannels(), wav.getframerate()
        require(
            ch in (1, 2) and wav.getsampwidth() == 2 and 8000 <= rate <= 96000,
            "use mono/stereo signed 16-bit PCM WAV",
        )
        pcm = tmp / "import.pcm"
        pcm.write_bytes(wav.readframes(min(rate * 60, wav.getnframes())))
    return [
        "-f",
        "s16le",
        "-ar",
        str(rate),
        "-ac",
        str(ch),
        "-i",
        str(pcm),
        "-c:a",
        "aac",
    ]


def perform(p, op, a, check, emit):
    sound = (lambda tmp: audio_args(p, a["audio"], tmp)) if "audio" in a else None
    return render(p, op, a, check, frame, (540, 960), (1080, 1920), sound)
