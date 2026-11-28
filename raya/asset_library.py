"""License-tagged, digest-bound operator assets. Imported metadata cannot run code."""

import hashlib
import re
from . import files
from .core import identifier, require, text_field


def validate_args(op, a):
    require(
        set(a) == {"name", "file", "sha256", "source", "license"}
        and re.fullmatch(r"[a-f0-9]{64}", a["sha256"]),
        "Review the asset digest",
    )
    identifier(a["name"], "asset")
    files.filename(a["file"])
    require(
        a["file"].lower().endswith((".png", ".jpg", ".jpeg", ".wav")),
        "Choose an image or PCM WAV",
    )
    text_field(a["source"], "source and author", 240)
    require(
        a["license"]
        in ("CC0-1.0", "CC-BY-4.0", "Apache-2.0", "MIT", "owner-authorized"),
        "Declare the applicable license and source",
    )


def checked(p, a):
    path = files.directory(p, "imports") / files.filename(a["file"])
    require(files.stamp(path)[2] <= 32 * 1024**2, "Asset exceeds 32 MiB")
    raw = path.read_bytes()
    require(
        hashlib.sha256(raw).hexdigest() == a["sha256"], "Asset changed since review"
    )
    return raw


def perform(p, op, a, check, emit):
    import io

    check()
    raw = checked(p, a)
    if a["file"].lower().endswith(".wav"):
        import wave

        with wave.open(io.BytesIO(raw), "rb") as wav:
            require(
                wav.getcomptype() == "NONE"
                and wav.getsampwidth() == 2
                and wav.getnchannels() in (1, 2),
                "Choose 16-bit PCM WAV",
            )
    else:
        from PIL import Image

        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as image:
            require(
                image.width * image.height <= 8_000_000, "Asset exceeds pixel limit"
            )
            image.verify()
    with p.transaction():
        check()
        require(len(p.all("assets")) < 128 or p.get("assets", a["name"]), "Asset limit")
        p.put("assets", a["name"], a)
    return {"asset": a["name"], "license": a["license"], "source": a["source"]}
