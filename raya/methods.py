"""Versioned owner corrections and suggestions drawn from completed receipt pairs."""

import json
import time
from .core import digest, require, identifier, text_field
from . import studio
from .reactor.services import protected

SAFE = {"evolution-health", "dependency-check", "ocr-check"}


def validate_args(op, a):
    identifier(a.get("name"), "rule")
    if op == "correction-save":
        require(
            set(a) == {"name", "text", "revision"} and type(a["revision"]) is int,
            "Expected correction revision",
        )
        text_field(a["text"], "correction", 512)
    else:
        require(
            set(a) == {"name", "revision"} and type(a["revision"]) is int,
            "Expected correction revision",
        )


def perform(p, op, a, check, emit):
    with p.transaction():
        check()
        require(not protected(p, a), "Protected correction")
        old = p.get("corrections", a["name"], {"version": 0, "revisions": []})
        require(old["version"] == a["revision"], "Correction changed; review again")
        require(old["version"] or len(p.all("corrections")) < 64, "Correction limit")
        if op == "correction-delete":
            p.drop("corrections", a["name"])
            return {"removed": a["name"]}
        changes = old["revisions"] + [a["text"]] if op == "correction-save" else []
        if op == "correction-undo":
            changes = old["revisions"][:-1]
            require(changes, "No previous correction")
        value = dict(version=old["version"] + 1, revisions=changes[-5:])
        p.put("corrections", a["name"], value)
        return {"saved": a["name"], "version": value["version"]}


def suggestions(p):
    rows = p.db.execute("""SELECT json_extract(value,'$.operation'),json_extract(value,'$.destination'),json_extract(value,'$.state') FROM objects
                        WHERE kind='requests' ORDER BY rowid DESC LIMIT 128""").fetchall()[
        ::-1
    ]
    counts = {}
    for first, second in zip(rows, rows[1:]):
        if all(
            op == "studio" and key in SAFE and status == "completed"
            for op, key, status in (first, second)
        ):
            pair = (first[1], second[1])
            counts[pair] = counts.get(pair, 0) + 1
    return {"/".join(pair): n for pair, n in counts.items() if n >= 2}


def propose(p, pair):
    require(pair in suggestions(p), "No repeated successful pair")
    steps = [dict(operation=op, arguments={}) for op in pair.split("/")]
    steps[1]["after"] = [0]
    scope = sorted(
        {
            permission
            for step in steps
            for permission in studio.CATALOG[step["operation"]][1]
        }
    )
    return studio.plan(
        p,
        "flow-create",
        dict(name="learned-" + digest(pair)[:10], steps=steps, scope=scope),
    )
