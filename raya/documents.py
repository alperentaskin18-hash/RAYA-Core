"""Approved local analysis, interchange and transcript exports."""

import json
import re
from .core import identifier, require
from . import context, files
from .reactor.services import protected


def validate_args(op, a):
    if op in ("analyze-document", "memory-import"):
        require(
            set(a) == {"file", "sha256", "name"}
            and re.fullmatch(r"[a-f0-9]{64}", a["sha256"]),
            "Review the imported text digest",
        )
        files.filename(a["file"])
    elif op == "result-export":
        require(set(a) == {"name", "request"}, "Select a reviewed result")
        identifier(a["request"], "request")
    elif op == "conversation-export":
        require(set(a) == {"name", "thread"}, "Select a conversation")
        identifier(a["thread"], "thread")
    else:
        require(set(a) == {"name"}, "Export name required")
    identifier(a["name"], "name")


def perform(p, op, a, check, emit):
    check()
    if op in ("analyze-document", "memory-import"):
        text = files.import_text(p, a["file"], a["sha256"])
        require(not protected(p, text), "Protected document")
        if op == "memory-import":
            rows = json.loads(text)
            require(isinstance(rows, dict) and len(rows) <= 256, "Invalid memory file")
            with p.transaction():
                context.prune(p)
                existing = p.all("memory")
                require(
                    not existing.keys() & rows.keys()
                    and len(existing) + len(rows) <= 256,
                    "Duplicate keys or memory limit",
                )
                seen = {r["text"].strip().casefold() for r in existing.values()}
                for key, row in rows.items():
                    check()
                    require(
                        isinstance(row, dict)
                        and set(row) == {"text", "category", "expires"}
                        and type(row["expires"]) is int
                        and row["expires"] >= 0,
                        "Invalid memory record",
                    )
                    context.validate_args(
                        "memory-save",
                        dict(
                            name=key, text=row["text"], category=row["category"], days=0
                        ),
                    )
                    word = row["text"].strip().casefold()
                    require(word not in seen, "Duplicate fact")
                    seen.add(word)
                    p.put("memory", key, row)
                context.prune(p)
            return {"imported": len(rows)}
        from .agents import specialist

        results = {
            "source": a["file"],
            "source_sha256": a["sha256"],
            "characters": len(text),
            "words": len(text.split()),
            "keywords": specialist("keywords", text, []),
            "extract": specialist("extract", text, []),
        }
    elif op == "result-export":
        r = p.get("requests", a["request"])
        require(
            r
            and r["state"] == "completed"
            and r["operation"] == "studio"
            and r["destination"] in ("ocr", "document-ocr", "agents", "camera"),
            "Select a completed local analysis",
        )
        results = r["result"]
    elif op == "conversation-export":
        results = p.get("threads", a["thread"])
        require(results is not None, "Unknown conversation")
    else:
        with p.transaction():
            context.prune(p)
            results = p.all("memory")
    raw = json.dumps(results, ensure_ascii=False, indent=2).encode()
    require(not protected(p, results), "Protected output")
    return files.publish(p, a["name"] + ".txt", raw, check)
