"""Command-bar access to existing Core planners and bounded profile changes."""

import json
from .core import require, text_field
from . import studio

READ = {
    "ai-usage",
    "providers",
    "provider-status",
    "settings",
    "goals",
    "skills",
    "search",
    "due",
    "inventory",
    "plan",
    "digest",
    "discover",
    "flow-list",
    "cloud-status",
    "dev-list",
}
PLANNERS = {"browse", "tone", "speak", "export", "install", "remove", "run", "rollback"}
CHANGES = {
    "goal-create",
    "goal-state",
    "task-add",
    "handoff",
    "collect",
    "review",
    "note",
    "remind",
}


def validate_args(op, a):
    require(
        set(a) == {"command", "arguments"}
        and a["command"] in CHANGES
        and isinstance(a["arguments"], dict),
        "Unsupported profile change",
    )


def perform(p, op, a, check, emit):
    from .__main__ import dispatch

    with p.transaction():
        check()
        return dispatch(p, a["command"], a["arguments"])


def interpret(p, text):
    from .__main__ import dispatch
    from .context import prepare

    parts = text.split(maxsplit=2)
    if len(parts) == 1:
        return {
            "queries": sorted(READ),
            "review": sorted(PLANNERS | CHANGES | {"generate"}),
            "studio": list(studio.CATALOG),
        }
    command = parts[1]
    args = json.loads(parts[2]) if len(parts) > 2 else {}
    require(isinstance(args, dict), "JSON object required")
    if command in READ:
        return dispatch(p, command, args)
    if command in PLANNERS:
        request = dispatch(p, command, args)
        if request["operation"] in ("browse", "tone", "export", "speech"):
            p.put("command_review", request["id"], request["digest"])
        return request
    if command in CHANGES:
        return studio.plan(p, "core-change", dict(command=command, arguments=args))
    if command == "generate":
        return prepare(p, text_field(args.get("prompt"), "prompt", 8192))
    raise ValueError("Bu komut için özel ayar veya izin ekranını kullanın")
