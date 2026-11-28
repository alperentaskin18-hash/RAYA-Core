"""Local-only discovery of system tools and optional modules."""

import importlib.metadata
import os
from pathlib import Path
import shutil
import subprocess

TOOLS = {
    "ffmpeg": ("FFmpeg", "-version"),
    "ffprobe": ("FFmpeg", "-version"),
    "tesseract": ("Tesseract-OCR", "--version"),
}


def executable(name, profile=None):
    family, _ = TOOLS[name]
    found = shutil.which(name)
    if found and (os.name != "nt" or Path(found).suffix.lower() == ".exe"):
        return found
    if os.name == "nt":
        if profile:
            from .portable import binary

            installed = binary(profile, name)
            if installed:
                return installed
        for base in (os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
            if not base:
                continue
            for prefix in (Path(base) / family, Path(base) / "Programs" / family):
                for directory in (prefix, prefix / "bin"):
                    candidate = directory / (name + ".exe")
                    if candidate.is_file():
                        return str(candidate)
        local = os.environ.get("LOCALAPPDATA")
        if local:
            root = Path(local) / "Microsoft" / "WinGet" / "Packages"
            for family in (
                ("Gyan.FFmpeg", "BtbN.FFmpeg")
                if name.startswith("ff")
                else ("UB-Mannheim.TesseractOCR",)
            ):
                for package in root.glob(family + "_*"):
                    for pattern in (
                        name + ".exe",
                        "bin/" + name + ".exe",
                        "*/bin/" + name + ".exe",
                    ):
                        candidate = next(package.glob(pattern), None)
                        if candidate and candidate.is_file():
                            return str(candidate)
    else:
        for base in ("/usr/bin", "/usr/local/bin", "/opt/homebrew/bin"):
            if (Path(base) / name).is_file():
                return str(Path(base) / name)
    return None


def report(profile=None):
    result = {}
    for name, (_, flag) in TOOLS.items():
        path = executable(name, profile)
        if not path:
            result[name] = {"available": False}
            continue
        try:
            output = subprocess.check_output(
                [path, flag], timeout=4, stderr=subprocess.STDOUT
            )
            result[name] = {
                "available": True,
                "version": output.decode(errors="replace").splitlines()[0][:150],
                "path": path,
            }
            if name == "tesseract":
                result[name]["languages"] = (
                    subprocess.check_output([path, "--list-langs"], timeout=4)
                    .decode(errors="replace")
                    .splitlines()[1:]
                )
        except (OSError, subprocess.SubprocessError, IndexError):
            result[name] = {
                "available": False,
                "path": path,
                "error": "Version probe failed",
            }
    for name in (
        "opencv-python-headless",
        "sounddevice",
        "vosk",
        "pocketsphinx",
        "mediapipe",
    ):
        try:
            result[name] = {"version": importlib.metadata.version(name)}
        except importlib.metadata.PackageNotFoundError:
            result[name] = {"available": False}
    return result


OCR_REVISION = "87416418657359cb625c412a48b6e1d6d41c29bd"
TURKISH = {
    "language": "tur",
    "url": f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/{OCR_REVISION}/tur.traineddata",
    "sha256": "7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7",
    "bytes": 4550554,
}


def validate_args(op, a):
    from .core import require

    require(
        (op == "dependency-check" and not a)
        or (op == "install-ocr-tur" and a == TURKISH),
        "Only the pinned Turkish OCR package is installable",
    )


def perform(p, op, a, check, emit):
    if op == "dependency-check":
        from .voice import settings

        result = report(p)
        cfg = settings(p)
        result["voice"] = {
            k: cfg.get(k) for k in ("language", "recognizer", "synthesis")
        }
        result["voice"]["asr_model_directory"] = bool(
            cfg["asr_model"] and Path(cfg["asr_model"]).is_dir()
        )
        result["voice"]["tts_model_file"] = bool(
            cfg["tts_model"] and Path(cfg["tts_model"]).is_file()
        )
        path = executable("ffmpeg", p)
        if path:
            try:
                lines = subprocess.check_output(
                    [path, "-hide_banner", "-encoders"],
                    stderr=subprocess.STDOUT,
                    timeout=4,
                ).decode(errors="replace")
                result["encoders"] = {
                    "libx264": " libx264 " in lines,
                    "h264_nvenc_listed": " h264_nvenc " in lines,
                    "gpu_runtime": "unverified",
                }
            except (OSError, subprocess.SubprocessError):
                result["encoders"] = {"gpu_runtime": "unknown"}
        from .storage import child

        installed = child(
            child(p.directory, "ocr-data", directory=True), "tur.traineddata"
        )
        result["profile_turkish_ocr"] = installed.is_file()
        result["disk_free_bytes"] = shutil.disk_usage(p.directory).free
        return result
    import hashlib
    import tempfile
    from .storage import child
    from .core import require
    from urllib.request import build_opener
    from .learning import NoRedirect
    from .engine import config

    require(not config(p)["offline"], "Offline mode prevents model downloads")
    folder = child(p.directory, "ocr-data", directory=True)
    folder.mkdir(mode=0o700, exist_ok=True)
    target = child(folder, "tur.traineddata")
    require(
        not target.exists() and shutil.disk_usage(folder).free > a["bytes"] + 1024**2,
        "Model exists or insufficient disk space",
    )
    h = hashlib.sha256()
    total = 0
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        path = Path(tmp.name)
        try:
            check()
            with build_opener(NoRedirect()).open(a["url"], timeout=8) as stream:
                while block := stream.read(65536):
                    check()
                    total += len(block)
                    require(total <= a["bytes"], "Unexpected package size")
                    tmp.write(block)
                    h.update(block)
                    if emit and total % 524288 == 0:
                        emit(f"{total}/{a['bytes']} B\n")
            tmp.close()
            require(
                total == a["bytes"] and h.hexdigest() == a["sha256"],
                "Model integrity mismatch",
            )
            check()
            installed_stat = path.stat()
            os.link(path, target)
            path.unlink()
            from .document_ocr import verify_turkish

            try:
                sample = verify_turkish(p, check)
            except BaseException:
                if os.path.samestat(installed_stat, target.lstat()):
                    target.unlink()
                raise
        finally:
            tmp.close()
            path.unlink(missing_ok=True)
    return {
        "verified_printed_sample": sample,
        "installed": "tur",
        "sha256": h.hexdigest(),
        "bytes": total,
    }
