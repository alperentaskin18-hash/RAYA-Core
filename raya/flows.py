"""Checkpointed workflows. Each effect consumes its own Core request."""

import time
from . import studio
from .core import identifier, require


def validate_args(op, a):
    if op in ("flow-rollback", "flow-recover"):
        require(a.keys() == {"name", "request"}, "exact receipt required")
        identifier(a["request"], "request")
    else:
        require(
            a.keys() == {"name", "steps", "scope"}
            and isinstance(a["steps"], list)
            and 1 <= len(a["steps"]) <= 12
            and isinstance(a["scope"], list),
            "invalid workflow",
        )
        scope = set()
        for index, step in enumerate(a["steps"]):
            require(
                isinstance(step, dict)
                and {"operation", "arguments"}
                <= step.keys()
                <= {
                    "operation",
                    "arguments",
                    "repeat",
                    "after",
                    "if_workspace",
                    "retries",
                }
                and step["operation"]
                not in ("flow-create", "flow-rollback", "flow-recover"),
                "invalid workflow step",
            )
            require(
                type(step.get("repeat", 1)) is int and 1 <= step.get("repeat", 1) <= 3,
                "Repeat limit is three",
            )
            retries = step.get("retries", 0)
            require(
                type(retries) is int
                and 0 <= retries <= 2
                and (
                    not retries
                    or step["operation"]
                    in ("dependency-check", "displays", "document-ocr")
                ),
                "Only read-only steps support retry",
            )
            deps = step.get("after", [])
            require(
                isinstance(deps, list)
                and all(type(n) is int and 0 <= n < index for n in deps),
                "Dependencies must precede this step",
            )
            if "if_workspace" in step:
                identifier(step["if_workspace"], "workspace condition")
            studio.validate(step["operation"], step["arguments"])
            scope.update(studio.CATALOG[step["operation"]][1])
        require(
            sorted(scope) == sorted(a["scope"]),
            "scope must exactly match planned permissions",
        )
    identifier(a["name"], "workflow name")


def audit(flow, event):
    flow["audit"] = (flow["audit"] + [{"at": int(time.time()), "event": event}])[-128:]


def perform(p, op, a, check, emit):
    name = a["name"]
    with p.transaction():
        check()
        f = p.get("flows", name)
        if op == "flow-create":
            require(not f, "workflow already exists")
            f = dict(
                a,
                epoch=studio.epoch(p),
                state="ready",
                cursor=0,
                receipt=None,
                audit=[],
                history=[],
            )
            audit(f, "created")
        elif op == "flow-recover":
            require(
                f and f["receipt"] == a["request"] and f["epoch"] != studio.epoch(p),
                "Emergency-stop this exact interrupted workflow first",
            )
            receipt = p.get("requests", a["request"])
            require(
                receipt and receipt["state"] == "in_progress",
                "Use normal receipt reconciliation",
            )
            f.update(state="cancelled", receipt=None, unresolved_receipt=a["request"])
            f.pop("stop_after", None)
            audit(f, "abandoned after stop; effect unknown " + a["request"])
        else:
            require(
                f
                and f["state"] in ("completed", "paused", "cancelled")
                and f["history"]
                and f["history"][-1] == a["request"],
                "only the latest completed workspace step supports rollback",
            )
            r = p.get("requests", a["request"])
            require(
                r["destination"] == "workspace" and r["state"] == "completed",
                "unsupported rollback",
            )
            workspace = r["content"]["name"]
            require(
                p.get("workspace_revision", workspace) == r["request_id"],
                "workspace has changed",
            )
            undo = p.get("workspace_undo", r["request_id"])
            if undo["previous"] is None:
                p.drop("workspaces", workspace)
            else:
                p.put("workspaces", workspace, undo["previous"])
            p.put("workspace_revision", workspace, undo["revision"])
            f["history"].pop()
            f["state"] = "rolled_back"
            audit(f, "rolled back " + r["request_id"])
        p.put("flows", name, f)
    return f


def control(p, cmd, a):
    if cmd == "flow-dry-run":
        validate_args("flow-create", a)
        return {
            "steps": a["steps"],
            "permissions": a["scope"],
            "approvals": sum(s.get("repeat", 1) for s in a["steps"]),
            "effects": 0,
        }
    if cmd == "flow-list":
        return p.all("flows")
    name = a["name"]
    f = p.get("flows", name)
    require(f, "unknown workflow")
    token = f["receipt"]
    if token:
        r = p.get("requests", token)
        if r["state"] == "completed":
            f["history"].append(token)
            index = f["cursor"]
            step = f["steps"][index]
            if step["operation"] == "workspace":
                if p.get("workspace_revision", step["arguments"]["name"]) != token:
                    f.update(state="conflict", receipt=None, unresolved_receipt=token)
                    audit(f, "workspace changed before verification")
                    p.put("flows", name, f)
                    return {"workflow": f, "approval": None}
            f["retry_count"] = 0
            completed = f.get("iteration", 0) + 1
            if completed >= step.get("repeat", 1):
                f.setdefault("verified_steps", []).append(index)
                f["cursor"] += 1
                f["iteration"] = 0
            else:
                f["iteration"] = completed
            f["receipt"] = None
            f["state"] = "completed" if f["cursor"] == len(f["steps"]) else "ready"
            audit(f, "completed " + token)
        elif r["state"] not in ("pending", "in_progress"):
            f["receipt"] = None
            step = f["steps"][f["cursor"]]
            retry = r["state"] == "failed" and f.get("retry_count", 0) < step.get(
                "retries", 0
            )
            f["state"] = "ready" if retry else "paused"
            if retry:
                f["retry_count"] = f.get("retry_count", 0) + 1
            audit(f, r["state"] + " " + token)
    if f.get("stop_after") and not f["receipt"]:
        f["state"] = f.pop("stop_after")
        audit(f, f["state"])
    if f["epoch"] != studio.epoch(p) and f["state"] in ("ready", "review", "paused"):
        if f["receipt"]:
            r = p.get("requests", f["receipt"])
            if r["state"] == "pending":
                studio.cancel(p, f["receipt"])
                f["receipt"] = None
        if not f["receipt"]:
            f["epoch"] = studio.epoch(p)
            f["state"] = "paused"
            audit(f, "emergency stop")
    proposal = None
    while cmd == "flow-next" and f["state"] == "ready":
        step = f["steps"][f["cursor"]]
        if all(
            n in f.get("verified_steps", list(range(f["cursor"])))
            for n in step.get("after", [])
        ) and ("if_workspace" not in step or p.get("workspaces", step["if_workspace"])):
            break
        audit(f, "condition skipped step " + str(f["cursor"]))
        f.setdefault("verified_steps", [])
        f["cursor"] += 1
        if f["cursor"] == len(f["steps"]):
            f["state"] = "completed"
    if cmd == "flow-next" and f["state"] == "ready":
        s = f["steps"][f["cursor"]]
        proposal = studio.plan(p, s["operation"], s["arguments"])
        f["receipt"] = proposal["id"]
        f["state"] = "review"
        audit(f, "proposed " + proposal["id"])
    elif cmd in ("flow-pause", "flow-cancel") and f["state"] not in (
        "completed",
        "rolled_back",
        "cancelled",
    ):
        if f["receipt"]:
            r = p.get("requests", f["receipt"])
            studio.cancel(p, f["receipt"])
            if r["state"] == "pending":
                f["receipt"] = None
        target = "paused" if cmd == "flow-pause" else "cancelled"
        if f["receipt"]:
            f["stop_after"] = target
            f["state"] = "stopping"
        else:
            f["state"] = target
        audit(f, f["state"])
    elif cmd == "flow-resume":
        require(f["state"] == "paused", "workflow is not paused")
        f["state"] = "ready"
        audit(f, "resumed")
    else:
        require(
            cmd in ("flow-status", "flow-next", "flow-pause", "flow-cancel"),
            "unknown workflow command",
        )
    p.put("flows", name, f)
    return {
        "workflow": f,
        "approval": proposal
        or (p.get("requests", f["receipt"]) if f["receipt"] else None),
    }
