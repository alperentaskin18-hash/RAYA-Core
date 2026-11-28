"""Install a pinned Windows FFmpeg archive, without running an installer."""

import hashlib
import os
from pathlib import Path
import platform
import shutil
import tempfile
import urllib.request
from urllib.parse import urlsplit
import zipfile
from . import engine
from .core import require
from .storage import child

FFMPEG = {
    "package": "Gyan.FFmpeg",
    "version": "8.1.1",
    "architecture": "x64",
    "url": "https://github.com/GyanD/codexffmpeg/releases/download/8.1.1/ffmpeg-8.1.1-full_build.zip",
    "sha256": "49b28c5f16addd40239a66949973458769b7056fb7752c30ac0d53389d09a552",
}
LIMIT = 256 * 1024**2


class ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        require(
            url.scheme == "https"
            and not url.username
            and not url.password
            and url.port in (None, 443)
            and url.hostname
            in {
                "github.com",
                "release-assets.githubusercontent.com",
                "objects.githubusercontent.com",
            },
            "Untrusted release redirect",
        )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def validate_args(op, a):
    require(a == FFMPEG, "Use the pinned portable package and digest")


def folder(p):
    return child(p.directory, "ffmpeg-8_1_1", directory=True)


def binary(p, name):
    if name not in ("ffmpeg", "ffprobe"):
        return None
    base = folder(p)
    if not base.is_dir():
        return None
    path = child(base, name + ".exe")
    require(path.is_file(), "Incomplete portable tool installation")
    import json

    receipt = json.loads(child(base, "checksums.json").read_bytes())
    with path.open("rb") as f:
        require(
            hashlib.file_digest(f, "sha256").hexdigest() == receipt.get(name),
            "Portable executable changed",
        )
    return str(path)


def perform(p, op, a, check, emit):
    import json

    require(
        os.name == "nt" and platform.machine().lower() in ("amd64", "x86_64"),
        "This archive requires x64 Windows",
    )
    require(not engine.config(p)["offline"], "Offline mode prevents installation")
    target = folder(p)
    require(not target.exists(), "Portable installation already present")
    require(
        shutil.disk_usage(p.directory).free > 1024**3, "Reserve 1 GiB for installation"
    )
    with tempfile.TemporaryDirectory(dir=p.directory) as tmp:
        stage = Path(tmp) / "package"
        stage.mkdir()
        archive = stage / "upstream.zip"
        h = hashlib.sha256()
        total = 0
        check()
        with (
            urllib.request.build_opener(ReleaseRedirect()).open(
                a["url"], timeout=10
            ) as src,
            archive.open("xb") as dst,
        ):
            while block := src.read(256 * 1024):
                check()
                total += len(block)
                require(total <= LIMIT, "Release archive exceeds limit")
                dst.write(block)
                h.update(block)
                if emit and total % (4 * 1024**2) == 0:
                    emit(f"{total // 1024**2} MiB\n")
        require(h.hexdigest() == a["sha256"], "Release archive checksum mismatch")
        sums = {}
        with zipfile.ZipFile(archive) as package:
            for name in ("ffmpeg", "ffprobe"):
                entry = package.getinfo(
                    f"ffmpeg-{a['version']}-full_build/bin/{name}.exe"
                )
                require(
                    entry.file_size <= 320 * 1024**2, "Portable executable too large"
                )
                h = hashlib.sha256()
                with (
                    package.open(entry) as src,
                    (stage / (name + ".exe")).open("xb") as dst,
                ):
                    while block := src.read(256 * 1024):
                        check()
                        dst.write(block)
                        h.update(block)
                sums[name] = h.hexdigest()
        (stage / "checksums.json").write_text(json.dumps(sums))
        check()
        os.rename(stage, target)
    return {
        "package": a["package"],
        "version": a["version"],
        "archive_sha256": a["sha256"],
        "executables": sums,
    }
