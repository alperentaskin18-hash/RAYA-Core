"""Reviewed file transfers between the profile and explicit user document locations."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from .core import require
from .storage import child

EXTENSIONS = {
    ".txt",
    ".png",
    ".jpg",
    ".jpeg",
    ".wav",
    ".mp4",
    ".gif",
    ".csv",
    ".pdf",
    ".tif",
    ".tiff",
}
LIMIT = 128 * 1024 * 1024
LOCATIONS = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads"}


def filename(name):
    require(
        isinstance(name, str)
        and re.fullmatch(r"[\w -]{1,80}\.[a-zA-Z0-9]{1,5}", name)
        and Path(name).suffix.lower() in EXTENSIONS,
        "Choose a supported document, image, video or PCM file",
    )
    return name


def pick_directory(p, path):
    path = Path(path)
    require(
        path.is_absolute()
        and path == path.resolve(strict=True)
        and path.is_dir()
        and path != Path(path.anchor)
        and not any(part.startswith(".") for part in path.parts)
        and not path.is_relative_to(p.directory)
        and not path.is_relative_to(Path(__file__).resolve().parent.parent),
        "Choose a user document directory outside protected locations",
    )
    require(
        len(p.all("picked_directories")) < 64 or p.get("picked_directories", str(path)),
        "Folder grant limit",
    )
    key = "selected:" + str(path)
    st = path.stat()
    p.put("picked_directories", str(path), [st.st_dev, st.st_ino])
    return key


def directory(p, location):
    if location in ("imports", "exports"):
        path = child(p.directory, location, directory=True)
        path.mkdir(mode=0o700, exist_ok=True)
    elif isinstance(location, str) and location.startswith("selected:"):
        path = Path(location[9:])
        record = p.get("picked_directories", str(path))
        require(
            record and path.is_absolute() and path.is_dir(),
            "Choose destination using the file picker",
        )
        st = path.stat()
        require(record == [st.st_dev, st.st_ino], "Selected folder changed")
    else:
        require(location in LOCATIONS, "Select Desktop, Documents or Downloads")
        path = Path.home() / LOCATIONS[location]
        require(path.is_dir(), "Selected system folder is unavailable")
    for part in (path, *path.parents):
        info = part.lstat()
        require(
            not stat.S_ISLNK(info.st_mode)
            and not getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "Linked or redirected location is unavailable",
        )
    return path


def stamp(path):
    info = path.lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and info.st_size <= LIMIT
        and not getattr(info, "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT,
        "Unsupported, linked or oversized file",
    )
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def validate_args(op, a):
    if op == "output-location":
        require(
            set(a) == {"operation", "location"}
            and a["location"] in (*LOCATIONS, "exports")
            and a["operation"]
            in (
                "default",
                "project-render",
                "stickman",
                "shorts",
                "cinema",
                "analyze-document",
                "memory-export",
                "conversation-export",
            ),
            "Invalid output preference",
        )
        return
    if op == "file-open":
        require(
            set(a) == {"name", "location", "version", "folder"}
            and a["location"] in ("imports", "exports")
            and type(a["folder"]) is bool,
            "Invalid open request",
        )
        filename(a["name"])
        require(
            a["folder"] or a["name"].lower().endswith((".wav", ".mp4")),
            "Internal preview required",
        )
        require(
            isinstance(a["version"], list) and len(a["version"]) == 4,
            "File identity required",
        )
        return
    require(
        {"location", "source", "name", "version"}
        <= set(a)
        <= {"location", "source", "name", "version", "replace_sha256", "source_sha256"}
        and isinstance(a["location"], str)
        and (a["location"] in LOCATIONS or a["location"].startswith("selected:")),
        "Invalid transfer",
    )
    if "source_sha256" in a:
        require(
            op == "file-copy" and re.fullmatch("[0-9a-f]{64}", a["source_sha256"]),
            "Reviewed source digest required",
        )
    if "replace_sha256" in a:
        require(
            op == "file-copy" and re.fullmatch(r"[a-f0-9]{64}", a["replace_sha256"]),
            "Exact overwrite approval required",
        )
    filename(a["source"])
    filename(a["name"])
    require(
        Path(a["name"]).suffix.lower() == Path(a["source"]).suffix.lower(),
        "Keep the original file format",
    )
    require(
        isinstance(a["version"], list)
        and len(a["version"]) == 4
        and all(type(x) is int for x in a["version"]),
        "Missing source identity",
    )


def proposal(p, op, location, name, target=None, replace=False, source_sha256=None):
    from .studio import plan

    directory(p, location)
    src = directory(p, location if op == "file-import" else "exports") / filename(name)
    args = dict(
        location=location,
        source=name,
        name=filename(target or name),
        version=stamp(src),
    )
    if source_sha256:
        args["source_sha256"] = source_sha256
    if replace:
        require(op == "file-copy", "Imports never overwrite")
        path = directory(p, location) / args["name"]
        stamp(path)
        with path.open("rb") as f:
            args["replace_sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    return plan(p, op, args)


def perform(p, op, a, check, emit):
    if op == "output-location":
        with p.transaction():
            check()
            p.put("output_locations", a["operation"], a["location"])
        return a
    if op == "file-open":
        folder = directory(p, a["location"])
        item = folder / a["name"]
        require(stamp(item) == a["version"], "File changed")
        check()
        if not a["folder"]:
            with item.open("rb") as stream:
                header = stream.read(12)
            require(
                (
                    item.suffix.lower() == ".wav"
                    and header[:4] == b"RIFF"
                    and header[8:] == b"WAVE"
                )
                or (item.suffix.lower() == ".mp4" and header[4:8] == b"ftyp"),
                "Unrecognized media container",
            )
        path = folder if a["folder"] else item
        if os.name == "nt":
            os.startfile(path)
        else:
            import subprocess, sys

            subprocess.Popen(
                ["open" if sys.platform == "darwin" else "xdg-open", str(path)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return {"dispatched": str(path)}
    importing = op == "file-import"
    src = directory(p, a["location"] if importing else "exports") / a["source"]
    folder = directory(p, "imports" if importing else a["location"])
    target = folder / a["name"]
    require(
        shutil.disk_usage(folder).free > a["version"][2] + 1024 * 1024,
        "Insufficient disk space",
    )
    from .transfer_io import copy

    checksum = copy(src, target, a, check)
    receipt = dict(
        name=target.name,
        location="imports" if importing else a["location"],
        sha256=checksum,
        bytes=a["version"][2],
    )
    with p.transaction():
        p.put("file_history", receipt["location"] + "/" + target.name, receipt)
    return receipt


def recent(p, query=""):
    rows = []
    for root in ("exports", "imports"):
        folder = directory(p, root)
        for item in folder.iterdir():
            if len(rows) >= 1024:
                break
            if (
                item.suffix.lower() not in EXTENSIONS
                or query.casefold() not in item.name.casefold()
            ):
                continue
            try:
                identity = stamp(item)
                filename(item.name)
            except (ValueError, OSError):
                continue
            rows.append(
                dict(
                    location=root,
                    name=item.name,
                    bytes=identity[2],
                    type=item.suffix.lower()[1:],
                    path=str(item),
                    modified_ns=identity[3],
                )
            )
    return sorted(rows, key=lambda r: r["modified_ns"], reverse=True)[:100]


def publish(p, name, data, check):
    folder = directory(p, "exports")
    target = folder / filename(name)
    require(
        len(data) <= LIMIT and shutil.disk_usage(folder).free > len(data) + 1024**2,
        "Insufficient storage",
    )
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            check()
            os.link(tmp, target)
        finally:
            f.close()
            tmp.unlink(missing_ok=True)
    return dict(file=name, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))


def import_text(p, name, expected):
    path = directory(p, "imports") / filename(name)
    require(
        name.endswith(".txt") and stamp(path)[2] <= 65536,
        "Choose a UTF-8 text file of at most 64 KiB",
    )
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "Attachment changed")
    return raw.decode("utf-8")


def imported_digest(p, name):
    path = directory(p, "imports") / filename(name)
    limit = 4 * 1024**2 if path.suffix.lower() in (".png", ".jpg", ".jpeg") else 65536
    require(stamp(path)[2] <= limit, "Select a bounded image or small text attachment")
    return hashlib.sha256(path.read_bytes()).hexdigest()
