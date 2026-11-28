"""Reviewed local maintenance using validated data and fresh restore profiles."""

import hashlib
import json
import os
import tempfile
from pathlib import Path
from uuid import uuid4
from .core import Profile, digest, identifier, require, text_field
from .storage import child
from . import studio
from .reactor.services import protected


def validate_args(op, a):
    if op in ("backup", "backup-create-export", "backup-export", "diagnostics"):
        require(set(a) == {"name"}, "Backup name required")
    elif op == "restore":
        require(
            set(a) == {"name", "source", "sha256"}
            and isinstance(a["sha256"], str)
            and len(a["sha256"]) == 64,
            "Reviewed backup digest required",
        )
        identifier(a["source"], "backup")
    elif op == "backup-import":
        require(
            set(a) == {"name", "file", "sha256"} and len(a["sha256"]) == 64,
            "Backup identity required",
        )
        from .files import filename

        filename(a["file"])
    elif op == "notification-options":
        require(
            set(a) == {"native", "sound", "spoken"}
            and all(type(v) is bool for v in a.values()),
            "Choose notification outputs",
        )
        return
    elif op == "notification-state":
        require(
            set(a) == {"name", "read"} and type(a["read"]) is bool,
            "Select a notification",
        )
    elif op == "quiet-hours":
        require(
            set(a) == {"start", "end"}
            and all(type(x) is int and 0 <= x <= 23 for x in a.values()),
            "Invalid local hours",
        )
        return
    elif op == "resource-mode":
        require(
            a == {"mode": "balanced"} or a == {"mode": "low"},
            "Choose a resource profile",
        )
        return
    elif op == "skill-card":
        require(
            set(a)
            == {
                "name",
                "skill",
                "category",
                "instructions",
                "license",
                "version",
                "enabled",
            }
            and type(a["enabled"]) is bool
            and type(a["version"]) is int
            and 0 < a["version"] < 10000,
            "Invalid skill card",
        )
        for k, n in (
            ("category", 80),
            ("instructions", 3000),
            ("license", 100),
            ("skill", 128),
        ):
            text_field(a[k], k, n)
    elif op == "skill-rollback":
        require(set(a) == {"name"}, "Select a card")
    identifier(a["name"], "record")


def backup_path(p, name):
    folder = child(p.directory, "backups", directory=True)
    folder.mkdir(mode=0o700, exist_ok=True)
    return child(folder, identifier(name, "backup") + ".json")


def snapshot(p, check):
    require(
        p.db.execute("PRAGMA quick_check").fetchone()[0] == "ok",
        "Database consistency check failed",
    )
    sections = {}
    for kind in (
        "workspaces",
        "film_projects",
        "memory",
        "resource_policy",
        "quiet_hours",
    ):
        check()
        sections[kind] = p.all(kind)
    from .files import directory

    manifest = []
    for entry in directory(p, "exports").iterdir():
        check()
        if len(manifest) >= 512:
            raise ValueError("Export manifest limit")
        path = child(entry.parent, entry.name, directory=entry.is_dir())
        if path.is_file():
            manifest.append(dict(name=entry.name, size=entry.stat().st_size))
    settings = p.get("hud", "reactor")
    if settings:
        sections["display"] = {
            "reactor": {
                k: settings[k] for k in ("fps", "fullscreen", "paused") if k in settings
            }
        }
    settings = p.get("voice", "preferences")
    if settings:
        sections["voice"] = {
            "preferences": {
                k: settings[k]
                for k in ("language", "threshold", "silence_ms", "wake", "recognizer")
                if k in settings
            }
        }
    data = dict(schema=1, sections=sections, exports=manifest)
    require(not protected(p, data), "Remove protected material before backup")
    return data


def read_backup(p, source):
    path = backup_path(p, source)
    require(path.stat().st_size <= 4_000_000, "Backup too large")
    raw = path.read_bytes()
    data = json.loads(raw)
    require(
        isinstance(data, dict)
        and data.get("schema") == 1
        and {"workspaces", "film_projects", "memory", "resource_policy", "quiet_hours"}
        <= set(data["sections"])
        <= {
            "workspaces",
            "film_projects",
            "memory",
            "resource_policy",
            "quiet_hours",
            "display",
            "voice",
        }
        and not protected(p, data),
        "Unsupported or protected backup",
    )
    return data, hashlib.sha256(raw).hexdigest()


def preview(p, source):
    d, h = read_backup(p, source)
    return dict(
        source=source,
        sha256=h,
        sections={k: len(v) for k, v in d["sections"].items()},
        exports=len(d["exports"]),
    )


def restore(p, a, check):
    from . import film, context

    data, h = read_backup(p, a["source"])
    require(h == a["sha256"], "Backup changed")
    root = child(p.directory, "profiles", directory=True)
    root.mkdir(mode=0o700, exist_ok=True)
    dest = child(root, a["name"], directory=True)
    require(
        a["name"] != "default" and not dest.exists(), "Choose a new recovery profile"
    )
    with tempfile.TemporaryDirectory(dir=root) as staging:
        draft = Path(staging) / "verified"
        recovered = Profile(draft)
        try:
            with recovered.transaction():
                for kind, rows in data["sections"].items():
                    require(
                        isinstance(rows, dict) and len(rows) <= 256, "Invalid section"
                    )
                    for key, value in rows.items():
                        check()
                        identifier(key, "record")
                        if kind in ("film_projects", "workspaces"):
                            require(key == value["name"], "Key mismatch")
                            if kind == "workspaces":
                                studio.validate_workspace(value)
                            else:
                                film.validate_args("project-save", value)
                        elif kind == "memory":
                            require(
                                set(value) == {"category", "text", "expires"}
                                and type(value["expires"]) is int
                                and value["expires"] >= 0,
                                "Invalid memory",
                            )
                            context.validate_args(
                                "memory-save",
                                dict(
                                    name=key,
                                    text=value["text"],
                                    category=value["category"],
                                    days=0,
                                ),
                            )
                        elif kind == "display":
                            require(
                                key == "reactor"
                                and value.keys() <= {"fps", "fullscreen", "paused"}
                                and value.get("fps", 60) in (30, 60)
                                and all(
                                    type(value[k]) is bool
                                    for k in ("paused", "fullscreen")
                                    if k in value
                                ),
                                "Invalid display preferences",
                            )
                            recovered.put("hud", "reactor", value)
                            continue
                        elif kind == "voice":
                            from .voice import configure

                            require(
                                key == "preferences"
                                and value.keys()
                                <= {
                                    "language",
                                    "threshold",
                                    "silence_ms",
                                    "wake",
                                    "recognizer",
                                },
                                "Invalid voice preferences",
                            )
                            configure(recovered, value)
                            continue
                        else:
                            require(key == "active", "Invalid preference")
                            validate_args(
                                "quiet-hours"
                                if kind == "quiet_hours"
                                else "resource-mode",
                                value,
                            )
                        recovered.put(kind, key, value)
                require(
                    recovered.db.execute("PRAGMA integrity_check").fetchone()[0]
                    == "ok",
                    "Restore failed",
                )
        finally:
            recovered.db.close()
        check()
        # Publish the fully verified directory atomically, with no replacement.
        import sys, ctypes

        if os.name == "nt":
            os.rename(draft, dest)
        else:
            libc = ctypes.CDLL(None, use_errno=True)
            if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
                rc = libc.renameat2(
                    -100, os.fsencode(draft), -100, os.fsencode(dest), 1
                )
            elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
                rc = libc.renamex_np(os.fsencode(draft), os.fsencode(dest), 4)
            else:
                raise ValueError("Atomic no-replace directory restore unavailable")
            if rc:
                raise OSError(ctypes.get_errno(), "Cannot publish recovered profile")
    return {"restored": a["name"], "sha256": h}


def perform(p, op, a, check, emit):
    if op == "diagnostics":
        import platform, sys
        from .dependencies import report
        from .files import publish
        from .context import outcomes

        deps = report()
        for v in deps.values():
            if isinstance(v, dict):
                v.pop("path", None)
        data = dict(
            schema=1,
            platform=platform.system(),
            python=sys.version.split()[0],
            database=p.db.execute("PRAGMA quick_check").fetchone()[0],
            operations=outcomes(p),
            dependencies=deps,
        )
        return publish(
            p, a["name"] + ".txt", json.dumps(data, indent=2).encode(), check
        )
    if op == "restore":
        return restore(p, a, check)
    if op == "backup-create-export":
        created = perform(p, "backup", a, check, emit)
        out = perform(p, "backup-export", a, check, emit)
        return dict(out, snapshot=created)
    if op == "backup-export":
        require(
            backup_path(p, a["name"]).is_file(),
            "Yedek bulunamadı. Önce ‘Yedek al’ ile oluşturup dışa aktarın.",
        )
        from .files import publish

        data, _ = read_backup(p, a["name"])
        return publish(
            p,
            a["name"] + ".txt",
            json.dumps(data, sort_keys=True, ensure_ascii=False).encode(),
            check,
        )
    if op == "backup-import":
        from .files import directory, filename, stamp

        src = directory(p, "imports") / filename(a["file"])
        require(stamp(src)[2] <= 4_000_000, "Backup too large")
        raw = src.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == a["sha256"], "Backup changed")
        target = backup_path(p, a["name"])
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(raw)
                f.close()
                check()
                os.link(tmp, target)
                tmp.unlink()
                try:
                    return preview(p, a["name"])
                except BaseException:
                    target.unlink()
                    raise
            finally:
                f.close()
                tmp.unlink(missing_ok=True)
    if op == "backup":
        path = backup_path(p, a["name"])
        with p.transaction():
            raw = json.dumps(
                snapshot(p, check), ensure_ascii=False, sort_keys=True
            ).encode()
        require(len(raw) <= 4_000_000, "Backup too large")
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
                f.close()
                check()
                os.link(tmp, path)
            finally:
                f.close()
                tmp.unlink(missing_ok=True)
        return preview(p, a["name"])
    with p.transaction():
        check()
        if op == "notification-options":
            p.put("notification_prefs", "active", a)
        elif op == "notification-state":
            row = p.get("notifications", a["name"])
            require(row, "Unknown notification")
            row["read"] = a["read"]
            p.put("notifications", a["name"], row)
        elif op in ("quiet-hours", "resource-mode"):
            p.put(
                "quiet_hours" if op == "quiet-hours" else "resource_policy", "active", a
            )
        elif op in ("skill-card", "skill-rollback"):
            name = a["name"]
            current = p.get("skill_cards", name)
            archive = p.get("skill_versions", name, [])
            if op == "skill-card":
                skill = p.get("skills", a["skill"])
                require(skill, "Install a Core skill first")
                require(
                    not current
                    or current["skill"] == a["skill"]
                    and a["version"] > current["version"],
                    "Version or binding mismatch",
                )
                require(
                    not any(
                        k != name and v["skill"] == a["skill"]
                        for k, v in p.all("skill_cards").items()
                    ),
                    "Skill already has a card",
                )
                require(
                    not protected(p, a)
                    and a["license"] == skill["manifest"]["license"],
                    "License must match the installed manifest",
                )
                next_card = dict(a, integrity=digest(skill["manifest"]))
                if current:
                    archive.append(current)
            else:
                require(current and archive, "No previous version")
                next_card = archive.pop()
            skill = p.get("skills", next_card["skill"])
            require(
                skill and digest(skill["manifest"]) == next_card["integrity"],
                "Skill changed",
            )
            skill["activation"] = uuid4().hex
            skill["disabled"] = not next_card["enabled"]
            p.put("skills", next_card["skill"], skill)
            p.put("skill_cards", name, next_card)
            p.put("skill_versions", name, archive[-5:])
    return {"operation": op, "updated": True}
