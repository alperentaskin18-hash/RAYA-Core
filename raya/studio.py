"""Local workspaces and individually approved studio operations."""

import importlib
import json

from . import vault
from .core import digest, identifier, propose, require, text_field

# Every selectable operation names a trusted module and its exact permission set.
from .dependencies import TURKISH


CHART_EXAMPLE = dict(
    name="grafik",
    kind="bar",
    title="Ölçümler",
    x="Örnek",
    y="Değer",
    labels=["A", "B", "C"],
    values=[7, 12, 3],
    format="png",
)

CATALOG = {
    "interaction-settings": (
        "interaction",
        ["profile.preferences", "approval.configure"],
        dict(
            mode="MANUEL",
            text="auto",
            voice="gemini-live",
            language="tr",
            speaker="Charon",
            key="F8",
            toggle=False,
            global_ptt=False,
        ),
    ),
    **{
        op: ("methods", ["profile.correction"], args)
        for op, args in (
            (
                "correction-save",
                {"name": "language", "revision": 0, "text": "Türkçe yanıt ver"},
            ),
            ("correction-undo", {"name": "language", "revision": 1}),
            ("correction-delete", {"name": "language", "revision": 1}),
        )
    },
    "evolution-capabilities": ("evolution", ["profile.inspect"], {}),
    "worker-recover": ("worker_health", ["worker.recover"], {"request": "id"}),
    "gemini-live-catalog": ("intelligence", ["network.catalog"], {"route": "gemini"}),
    "omni-account-check": ("intelligence", ["network.quota"], {"route": "omni"}),
    "official-doc": (
        "evolution_support",
        ["network.official-document", "profile.reference"],
        {"topic": "tesseract"},
    ),
    "update-stage": (
        "evolution_support",
        ["git.read", "profile.stage"],
        {"base": "", "commit": ""},
    ),
    "update-rollback": ("evolution_support", ["profile.stage"], {}),
    "chart-export": ("charts", ["profile.export"], CHART_EXAMPLE),
    "backup-create-export": (
        "maintenance",
        ["profile.backup", "profile.export"],
        {"name": "snapshot"},
    ),
    "ocr-check": ("document_ocr", ["local.ocr"], {}),
    **{
        op: ("evolution", perms, example)
        for op, perms, example in [
            ("evolution-health", ["profile.inspect"], {}),
            (
                "evolution-config",
                ["autonomy.configure"],
                {"level": 1, "repair_catalog": False},
            ),
            ("evolution-repair", ["profile.cache"], {}),
            ("evolution-undo", ["profile.cache"], {}),
            ("evolution-skill", ["method.activate"], {"name": "health"}),
            ("evolution-use", ["profile.read"], {"name": "health"}),
            ("evolution-delete", ["method.delete"], {"name": "health"}),
            ("engineering-impact", ["source.read"], {"target": "voice"}),
            (
                "engineering-repair",
                ["git.worktree", "restricted.test"],
                {"target": "task-id"},
            ),
        ]
    },
    "gemini-live": (
        "live_session",
        ["external.audio.gemini", "audio.input", "audio.output"],
        {"route": "gemini", "seconds": 30, "voice": "Aoede", "binding": ""},
    ),
    "install-ffmpeg": ("portable", ["network.download", "profile.install"], {}),
    "result-export": (
        "documents",
        ["profile.read", "profile.export"],
        {"name": "result", "request": "receipt-id"},
    ),
    "flow-recover": (
        "flows",
        ["workflow.recover"],
        {"name": "brief", "request": "receipt-id"},
    ),
    "diagnostics": (
        "maintenance",
        ["system.inspect", "profile.export"],
        {"name": "diagnostics"},
    ),
    "desktop-sequence": (
        "reviewed_input",
        ["desktop.input", "screen.read"],
        {"window": "Notepad", "window_id": 1, "steps": [{"action": "focus"}]},
    ),
    "notification-options": (
        "maintenance",
        ["notification.local"],
        {"native": False, "sound": False, "spoken": False},
    ),
    "core-change": (
        "core_commands",
        ["profile.write"],
        {"command": "goal-create", "arguments": {"title": "Yeni hedef"}},
    ),
    "backup-export": (
        "maintenance",
        ["profile.backup", "profile.export"],
        {"name": "snapshot"},
    ),
    "backup-import": (
        "maintenance",
        ["profile.backup", "profile.media"],
        {"name": "snapshot", "file": "snapshot.txt", "sha256": ""},
    ),
    "output-location": (
        "files",
        ["profile.write"],
        {"operation": "default", "location": "exports"},
    ),
    "asset-register": (
        "asset_library",
        ["profile.media", "profile.write"],
        {
            "name": "illustration",
            "file": "art.png",
            "sha256": "",
            "source": "",
            "license": "",
        },
    ),
    "file-open": (
        "files",
        ["desktop.open"],
        {
            "name": "movie.mp4",
            "location": "exports",
            "folder": False,
            "version": [0, 0, 0, 0],
        },
    ),
    **{
        op: ("documents", perms, args)
        for op, perms, args in (
            ("memory-export", ["profile.read", "profile.export"], {"name": "memories"}),
            (
                "memory-import",
                ["profile.media", "profile.write"],
                {"file": "memories.txt", "sha256": "", "name": "import"},
            ),
            (
                "analyze-document",
                ["profile.media", "profile.export"],
                {"file": "notes.txt", "sha256": "", "name": "analysis"},
            ),
            (
                "conversation-export",
                ["profile.read", "profile.export"],
                {"name": "conversation", "thread": "general"},
            ),
        )
    },
    "team-create": ("teams", ["profile.write"], {}),
    "dependency-check": ("dependencies", ["system.inspect"], {}),
    "install-ocr-tur": (
        "dependencies",
        ["network.download", "profile.install"],
        TURKISH,
    ),
    **{
        op: ("maintenance", [perm], args)
        for op, perm, args in (
            ("backup", "profile.backup", {"name": "snapshot"}),
            (
                "restore",
                "profile.restore",
                {"name": "recovered", "source": "snapshot", "sha256": ""},
            ),
            (
                "notification-state",
                "profile.write",
                {"name": "notification", "read": True},
            ),
            ("quiet-hours", "profile.write", {"start": 22, "end": 8}),
            ("resource-mode", "profile.write", {"mode": "low"}),
            ("skill-rollback", "skill.configure", {"name": "card"}),
            (
                "skill-card",
                "skill.configure",
                {
                    "name": "card",
                    "skill": "local/reverse",
                    "category": "text",
                    "instructions": "Metni ters çevir",
                    "license": "Operator declaration required",
                    "version": 1,
                    "enabled": True,
                },
            ),
        )
    },
    "project-save": ("film", ["profile.write"], {}),
    "project-render": ("film", ["local.render", "profile.export"], {}),
    "document-ocr": (
        "document_ocr",
        ["profile.media", "ocr.local"],
        {
            "file": "page.png",
            "language": "eng",
            "rotation": 0,
            "page": 1,
            "filter": "contrast",
        },
    ),
    **{
        op: ("context", ["profile.write"], args)
        for op, args in {
            "memory-save": {
                "name": "project",
                "text": "Proje bağlamı",
                "category": "project",
                "days": 30,
            },
            "memory-delete": {"name": "project"},
            "conversation-select": {"name": "general"},
            "experience-save": {
                "name": "approach",
                "request": "receipt",
                "note": "Doğrulanmış yöntem",
            },
            "experience-delete": {"name": "approach"},
        }.items()
    },
    **{
        op: (
            "files",
            [perm],
            {
                "location": "desktop",
                "source": "notes.txt",
                "name": "notes.txt",
                "version": [0, 0, 0, 0],
            },
        )
        for op, perm in (("file-import", "file.import"), ("file-copy", "file.export"))
    },
    "cinema": (
        "cinema",
        ["local.render", "profile.export"],
        {
            "name": "listening-valley",
            "seconds": 30,
            "fps": 24,
            "format": "mp4",
            "grade": "dusk",
            "wind": 1,
            "travel": 480,
        },
    ),
    "shorts": (
        "shorts",
        ["profile.export", "local.render", "profile.media"],
        {"name": "pocket-atlas", "seconds": 60, "fps": 24, "format": "mp4"},
    ),
    "stickman": (
        "media_studio",
        ["profile.export", "local.render"],
        {"name": "signal-keeper", "seconds": 30, "fps": 24, "format": "mp4"},
    ),
    "flow-create": (
        "flows",
        ["workflow.write"],
        {
            "name": "brief",
            "scope": ["local.compute", "profile.write"],
            "steps": [
                {
                    "operation": "agents",
                    "arguments": {
                        "text": "Yerel görev. Sonucu incele.",
                        "budget": 12000,
                    },
                }
            ],
        },
    ),
    "flow-rollback": (
        "flows",
        ["profile.rollback"],
        {"name": "brief", "request": "receipt-id"},
    ),
    "schedule": (
        "scheduler",
        ["profile.write", "notification.local"],
        {
            "name": "reminder",
            "message": "Mola zamanı",
            "kind": "reminder",
            "at": 0,
            "interval": 0,
            "threshold": 85,
        },
    ),
    "schedule-remove": ("scheduler", ["profile.write"], {"name": "reminder"}),
    "agents": (
        "agents",
        ["local.compute", "profile.write"],
        {
            "text": "RAYA runs locally. Every sensitive action requires review.",
            "budget": 12000,
        },
    ),
    "gesture": (
        "gestures",
        ["camera.read", "gesture.local", "pointer.move", "hud.navigate"],
        {
            "device": 0,
            "seconds": 20,
            "mirror": True,
            "mapping": {
                "point": "ignore",
                "left": "previous",
                "right": "next",
                "palm": "cancel",
            },
        },
    ),
    "camera-devices": ("camera", ["camera.probe"], {"first": 0, "count": 4}),
    "camera": (
        "camera",
        ["camera.read", "vision.local"],
        {"device": 0, "seconds": 15, "analysis": ["motion", "faces"]},
    ),
    "displays": ("computer", ["desktop.inspect"], {}),
    "screen": ("computer", ["screen.read"], {"monitor": 1, "box": [0, 0, 640, 360]}),
    "ocr": (
        "computer",
        ["screen.read", "ocr.local"],
        {"monitor": 1, "box": [0, 0, 640, 360]},
    ),
    "input": (
        "computer",
        ["screen.read", "desktop.input"],
        {
            "window": "Pencere başlığı",
            "window_id": 1,
            "action": "move",
            "x": 40,
            "y": 40,
        },
    ),
    "workspace": (
        "studio",
        ["profile.write"],
        {
            "name": "project",
            "components": [
                {
                    "kind": "panel",
                    "label": "Proje özeti",
                    "value": "Yerel çalışma alanı",
                },
                {"kind": "chart", "label": "Ölçümler", "value": [2, 5, 3]},
                {"kind": "form", "label": "Başlık", "value": ""},
            ],
        },
    ),
}


def example(op):
    if op == "install-ffmpeg":
        from .portable import FFMPEG

        return dict(FFMPEG)
    if op == "team-create":
        from .teams import EXAMPLE
        import copy

        return copy.deepcopy(EXAMPLE)
    cfg = dict(CATALOG[op][2])
    if op in ("project-save", "project-render"):
        from .film import template

        return template("space")
    if op == "shorts":
        from .shorts import STORY

        cfg["story"] = STORY
    if op == "stickman":
        cfg.update(
            keyframes=[[0, 0.16], [0.39, 0.52], [0.56, 0.52], [0.85, 0.76], [1, 0.76]],
            zoom=0.08,
        )
    if op == "camera":
        cfg.update(resolution="640x480", fps=15)
    if op == "ocr":
        cfg.update(language="eng")
    if op == "gesture":
        cfg.update(
            cursor_enabled=False, hold_ms=1200, backend="silhouette", confidence=0.65
        )
    return cfg


def validate_workspace(a, *, nested=False):
    require(a.keys() == {"name", "components"}, "invalid workspace")
    identifier(a["name"], "workspace")
    items = a["components"]
    require(
        isinstance(items, list) and 1 <= len(items) <= 16, "1–16 components required"
    )
    for item in items:
        require(
            isinstance(item, dict) and item.keys() == {"kind", "label", "value"},
            "invalid component",
        )
        text_field(item["label"], "label", 64)
        kind, v = item["kind"], item["value"]
        if kind == "tabs":
            require(
                not nested and isinstance(v, list) and 1 <= len(v) <= 4,
                "Choose 1–4 tabs",
            )
            for tab in v:
                require(
                    isinstance(tab, dict) and set(tab) == {"title", "components"},
                    "Invalid tab",
                )
                text_field(tab["title"], "tab title", 32)
                validate_workspace(
                    {"name": "tab", "components": tab["components"]}, nested=True
                )
        elif kind == "chart":
            require(
                isinstance(v, list)
                and 1 <= len(v) <= 128
                and all(type(n) in (int, float) and abs(n) <= 1e12 for n in v),
                "invalid chart",
            )
        elif kind == "progress":
            require(type(v) in (int, float) and 0 <= v <= 100, "Progress must be 0–100")
        elif kind == "table":
            require(
                isinstance(v, list)
                and 1 <= len(v) <= 50
                and all(
                    isinstance(row, list)
                    and 1 <= len(row) <= 8
                    and len(row) == len(v[0])
                    and all(isinstance(cell, str) and len(cell) <= 200 for cell in row)
                    for row in v
                ),
                "Invalid table",
            )
        elif kind == "action":
            require(isinstance(v, str) and v in CATALOG, "Unknown action")
        elif kind == "preview":
            import re

            require(
                isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}\.png", v),
                "select a profile PNG",
            )
        else:
            require(
                kind in ("panel", "form", "card")
                and isinstance(v, str)
                and len(v) <= 2048,
                "invalid text component",
            )


def validate(op, a):
    require(
        op in CATALOG and isinstance(a, dict) and len(json.dumps(a)) <= 65536,
        "invalid operation",
    )
    module = importlib.import_module("." + CATALOG[op][0], __package__)
    if op == "workspace":
        validate_workspace(a)
    else:
        module.validate_args(op, a)
    return module


def epoch(p):
    return p.get("studio_control", "epoch", 0)


def plan(p, op, a):
    validate(op, a)
    if op == "gemini-live" and "conversation" in a:
        from .live_session import shared_context

        require(
            a["conversation"] == shared_context(p),
            "Review active conversation excerpts",
        )
    if op in ("memory-save", "experience-save"):
        from .reactor.services import protected

        require(not protected(p, a), "Protected content")
    require(not any(vault.contains(a, s) for s in vault.values(p)), "protected value")
    return propose(p, "studio", op, a, digest(epoch(p)), CATALOG[op][1])


def cancel(p, token):
    req = p.get("requests", token)
    require(
        req
        and req["operation"] == "studio"
        and req["state"] in ("pending", "in_progress"),
        "inactive studio request",
    )
    if req["state"] == "pending":
        req["state"] = "cancelled"
        p.put("requests", token, req)
    else:
        p.put("studio_cancel", token, True)
    return {
        "id": token,
        "state": "cancellation_requested"
        if req["state"] == "in_progress"
        else "cancelled",
    }


def halt(p):
    p.put("studio_control", "epoch", epoch(p) + 1)
    return {"epoch": epoch(p)}


def execute(p, req, emit, stop):
    from .engine import Cancelled

    op, a = req["destination"], req["content"]
    module = validate(op, a)

    from .worker_health import lease
    import time

    heartbeat = None

    def check():
        nonlocal heartbeat
        if heartbeat and time.time() - heartbeat["beat"] >= 5:
            heartbeat["beat"] = time.time()
            p.put("worker_leases", req["request_id"], heartbeat)
        if (
            (stop and stop.is_set())
            or digest(epoch(p)) != req["baseline"]
            or p.get("studio_cancel", req["request_id"])
        ):
            raise Cancelled("İşlem durduruldu")

    check()
    if op == "workspace":
        with p.transaction():
            check()
            name = a["name"]
            count = p.db.execute(
                "SELECT count(*) FROM objects WHERE kind='workspaces'"
            ).fetchone()[0]
            require(p.get("workspaces", name) or count < 64, "workspace limit reached")
            p.put(
                "workspace_undo",
                req["request_id"],
                {
                    "previous": p.get("workspaces", name),
                    "revision": p.get("workspace_revision", name),
                },
            )
            p.put("workspaces", name, a)
            p.put("workspace_revision", name, req["request_id"])
        return {"workspace": a["name"]}
    heartbeat = lease(p, req)
    p.put("worker_leases", req["request_id"], heartbeat)
    try:
        return module.perform(p, op, a, check, emit)
    except (Cancelled, ValueError, OSError, ImportError, RuntimeError):
        raise
    except Exception as exc:
        raise ValueError(f"{op}: {type(exc).__name__}: {str(exc)[:250]}") from exc
    finally:
        p.drop("worker_leases", req["request_id"])


def command(p, cmd, a):
    if cmd == "studio-transfer":
        from .files import proposal

        require(a["operation"] in ("file-import", "file-copy"), "Invalid transfer")
        return proposal(
            p,
            a["operation"],
            a["location"],
            a["source"],
            a["name"],
            a.get("replace") is True,
        )
    if cmd == "studio-plan":
        return plan(p, a["operation"], a["arguments"])
    if cmd == "studio-stop":
        return halt(p)
    if cmd == "studio-cancel":
        return cancel(p, a["id"])
    if cmd == "studio-notifications":
        return {"rules": p.all("schedules"), "history": p.all("notifications")}
    if cmd == "studio-status":
        return {
            "operations": {op: example(op) for op in CATALOG},
            "workspaces": list(p.all("workspaces")),
            "epoch": epoch(p),
        }
    raise ValueError("unknown studio command")
