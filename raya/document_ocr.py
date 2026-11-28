"""Bounded local OCR with word-level confidence and image-relative boxes."""

import csv
import io
import subprocess
import time
from .core import require
from .dependencies import executable
from .files import directory, filename, stamp


def validate_args(op, a):
    if op == "ocr-check":
        require(not a, "No parameters")
        return
    require(
        {"file", "language", "rotation"}
        <= a.keys()
        <= {"file", "language", "rotation", "page", "filter"}
        and type(a.get("page", 1)) is int
        and 1 <= a.get("page", 1) <= 500
        and a["language"] in ("eng", "tur", "tur+eng"),
        "Select English or Turkish OCR",
    )
    require(a.get("filter", "contrast") in ("binary", "contrast"), "Unknown OCR filter")
    filename(a["file"])
    require(
        a["file"].lower().endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff", ".pdf"))
        and a["rotation"] in (0, 90, 180, 270),
        "Select an image and a quarter-turn rotation",
    )


def languages(exe, extra=()):
    proc = subprocess.run([exe, *extra, "--list-langs"], capture_output=True, timeout=4)
    require(proc.returncode == 0, "Tesseract dil listesi alınamadı")
    return sorted(
        {
            line.strip()
            for line in proc.stdout.decode(errors="replace").splitlines()
            if line.strip().isalpha()
        }
    )


def readiness(p):
    from .dependencies import TURKISH
    from .storage import child
    import hashlib

    exe = executable("tesseract", p)
    found = languages(exe) if exe else []
    folder = child(p.directory, "ocr-data", directory=True)
    data = child(folder, "tur.traineddata")
    valid = False
    if data.is_file() and data.stat().st_size == TURKISH["bytes"]:
        with data.open("rb") as stream:
            valid = (
                hashlib.file_digest(stream, "sha256").hexdigest() == TURKISH["sha256"]
            )
    return dict(
        engine=bool(exe),
        system_languages=found,
        profile_data_verified=valid,
        tur_available=bool(exe and (valid or "tur" in found)),
        next_action="install-ocr-tur"
        if exe and not valid and "tur" not in found
        else None,
    )


def verify_turkish(p, check):
    from PIL import Image, ImageDraw
    from .motion import font

    image = Image.new("RGB", (900, 115), "white")
    phrase = "Bugün küçük çocuk ışığı gördü."
    ImageDraw.Draw(image).text((20, 20), phrase, font=font(42), fill="black")
    result = recognize(image, "tur", check, profile=p)
    require(result["text"].strip() == phrase, "Türkçe basılı örnek doğrulanamadı")
    return phrase


def recognize(image, language, check, rotation=0, profile=None, filtering="contrast"):
    from PIL import Image, ImageOps, ImageFilter

    exe = executable("tesseract", profile)
    require(exe, "Install Tesseract and its eng/tur language data")
    image = ImageOps.exif_transpose(image).rotate(rotation, expand=True)
    size = image.size
    scale = 2 if image.width * image.height <= 2_000_000 else 1
    mono = ImageOps.autocontrast(image.convert("L").filter(ImageFilter.MedianFilter(3)))
    if filtering == "binary":
        hist = mono.histogram()
        total = sum(hist)
        weighted = sum(i * n for i, n in enumerate(hist))
        weight = left = 0
        score = -1
        threshold = 127
        for i, count in enumerate(hist):
            weight += count
            left += i * count
            if weight == 0 or weight == total:
                continue
            variance = (weighted * weight - left * total) ** 2 / (
                weight * (total - weight)
            )
            if variance > score:
                score = variance
                threshold = i
        mono = mono.point(lambda pixel: 255 if pixel > threshold else 0)
    if scale > 1:
        mono = mono.resize(
            (mono.width * scale, mono.height * scale), Image.Resampling.BICUBIC
        )
    buf = io.BytesIO()
    mono.save(buf, format="PNG")
    extra = []
    if profile and language == "tur":
        from .storage import child

        folder = child(profile.directory, "ocr-data", directory=True)
        if child(folder, "tur.traineddata").is_file():
            extra = ["--tessdata-dir", str(folder)]
    listed = languages(exe, extra)
    require(
        set(language.split("+")) <= set(listed),
        "OCR dili eksik: " + language + ". Türkçe OCR kurulumu işlemini inceleyin.",
    )
    process = subprocess.Popen(
        [
            exe,
            *extra,
            "stdin",
            "stdout",
            "-l",
            language,
            "--psm",
            "6",
            "-c",
            "tessedit_create_tsv=1",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        payload = buf.getvalue()
        deadline = time.monotonic() + 20
        while True:
            check()
            require(time.monotonic() < deadline, "OCR timed out")
            try:
                output, _ = process.communicate(payload, timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                payload = None
        require(
            process.returncode == 0,
            "OCR motoru başlatılamadı. Veri bütünlüğünü ve görüntüyü denetleyin: "
            + language,
        )
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    require(
        output.startswith(b"level\tpage_num"), "Local OCR did not produce word data"
    )
    words = []
    for row in csv.DictReader(
        io.StringIO(output.decode("utf-8", "replace")),
        delimiter="\t",
        quoting=csv.QUOTE_NONE,
    ):
        if row.get("level") == "5" and row.get("text", "").strip():
            words.append(
                dict(
                    text=row["text"][:128],
                    confidence=float(row["conf"]),
                    box=[
                        round(int(row[k]) / scale)
                        for k in ("left", "top", "width", "height")
                    ],
                )
            )
        if len(words) >= 2048:
            break
    return dict(
        text=" ".join(w["text"] for w in words),
        words=words,
        language=language,
        oriented_size=size,
    )


def perform(p, op, a, check, emit):
    if op == "ocr-check":
        return readiness(p)
    from PIL import Image

    path = directory(p, "imports") / a["file"]
    info = stamp(path)
    check()
    if path.suffix.lower() == ".pdf":
        import tempfile, shutil
        from pathlib import Path

        require(info[2] <= 8 * 1024**2, "PDF exceeds 8 MiB limit")
        exe = shutil.which("pdftoppm")
        require(exe, "Install Poppler pdftoppm for PDF rasterization")
        page = str(a.get("page", 1))
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / "page"
            args = [
                exe,
                "-q",
                "-f",
                page,
                "-l",
                page,
                "-singlefile",
                "-scale-to",
                "2200",
                "-png",
                str(path),
                str(prefix),
            ]
            proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                end = time.monotonic() + 15
                while proc.poll() is None:
                    check()
                    require(time.monotonic() < end, "PDF rasterization timeout")
                    time.sleep(0.05)
                require(
                    proc.returncode == 0 and prefix.with_suffix(".png").is_file(),
                    "Cannot render selected PDF page",
                )
                with Image.open(prefix.with_suffix(".png"), formats=["PNG"]) as image:
                    result = recognize(
                        image,
                        a["language"],
                        check,
                        a["rotation"],
                        p,
                        a.get("filter", "contrast"),
                    )
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    else:
        with Image.open(path, formats=["PNG", "JPEG", "TIFF"]) as image:
            try:
                image.seek(a.get("page", 1) - 1)
            except EOFError as exc:
                raise ValueError("Page unavailable") from exc
            require(
                image.width * image.height <= 8_000_000, "Image exceeds pixel limit"
            )
            result = recognize(
                image,
                a["language"],
                check,
                a["rotation"],
                p,
                a.get("filter", "contrast"),
            )
    from .reactor.services import protected

    require(not protected(p, result["text"]), "Protected text in OCR result")
    return dict(result, page=a.get("page", 1))
