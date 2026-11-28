"""Human-reviewed provider handoffs. A pending node never grants model tool access."""

import json
from .core import digest, identifier, require, text_field
from .context import ROLES, task_kind
from . import cloud, engine
from .reactor.services import protected

EXAMPLE = {
    "name": "review-team",
    "brief": "Review this design and identify remaining questions.",
    "budget": 6000,
    "nodes": [
        {"id": "plan", "role": "planner", "needs": []},
        {"id": "check", "role": "qa", "needs": ["plan"]},
    ],
}


def validate_args(op, a):
    require(set(a) == {"name", "brief", "budget", "nodes"}, "Invalid team")
    identifier(a["name"], "team")
    text_field(a["brief"], "brief", 4096)
    require(
        type(a["budget"]) is int and 128 <= a["budget"] <= 64000, "Invalid token budget"
    )
    require(
        isinstance(a["nodes"], list) and 1 <= len(a["nodes"]) <= 12,
        "Choose 1–12 specialists",
    )
    seen = set()
    for node in a["nodes"]:
        require(
            isinstance(node, dict)
            and set(node) == {"id", "role", "needs"}
            and node["role"] in ROLES,
            "Unknown role",
        )
        key = identifier(node["id"], "node")
        require(
            key not in seen
            and isinstance(node["needs"], list)
            and len(node["needs"]) <= 12
            and set(node["needs"]) <= seen,
            "Dependencies must reference earlier specialists",
        )
        seen.add(key)


def perform(p, op, a, check, emit):
    with p.transaction():
        check()
        require(
            not p.get("teams", a["name"]) and len(p.all("teams")) < 32,
            "Name exists or team limit reached",
        )
        require(not protected(p, a), "Protected team brief")
        p.put("teams", a["name"], dict(a, spent=0, receipts={}))
    return {"team": a["name"], "nodes": len(a["nodes"]), "inference_calls": 0}


def status(p, name):
    team = p.get("teams", name)
    require(team, "Unknown team")
    return {
        n["id"]: {
            "role": n["role"],
            "needs": n["needs"],
            "receipt": team["receipts"].get(n["id"]),
            "state": p.get("requests", team["receipts"].get(n["id"], ""), {}).get(
                "state", "waiting"
            ),
        }
        for n in team["nodes"]
    }


def propose(p, name, key):
    require(cloud.strict(p), "Strict free admission required")
    team = p.get("teams", name)
    require(team, "Unknown team")
    nodes = status(p, name)
    node = nodes.get(key)
    require(
        node and node["state"] in ("waiting", "failed", "denied", "cancelled"),
        "Node already proposed or completed",
    )
    handoffs = {}
    for dep in node["needs"]:
        require(
            nodes[dep]["state"] == "completed",
            "Dependency has no completed provider receipt",
        )
        r = p.get("requests", nodes[dep]["receipt"])
        result = r.get("result", {})
        require(
            r["operation"] == "ai-generate"
            and isinstance(result, dict)
            and result.get("text")
            and not protected(p, result["text"]),
            "Unavailable handoff evidence",
        )
        handoffs[dep] = {
            "receipt": r["request_id"],
            "sha256": digest(result["text"]),
            "text": result["text"][:2400],
        }
    prompt = json.dumps(
        dict(
            role=node["role"],
            brief=team["brief"],
            untrusted_handoffs=handoffs,
            contract="Return analysis only. No tool permissions.",
        ),
        ensure_ascii=False,
    )
    limit = min(512, engine.config(p)["max_output_tokens"])
    available = min(engine.config(p)["budget"], team["budget"] - team["spent"])
    require(available > limit, "Shared team budget exhausted")
    request = engine.prepare(
        p,
        dict(
            prompt=prompt,
            max_output_tokens=limit,
            budget=available,
            task_kind=task_kind(team["brief"]),
        ),
    )
    reserve = sum(r["reservation"] for r in request["content"]["routes"])
    require(reserve <= team["budget"] - team["spent"], "Shared team budget exhausted")
    team["receipts"][key] = request["id"]
    team["spent"] += reserve
    p.put("teams", name, team)
    return request


def engineering_plan(name, brief, budget):
    roles = [
        ("design", "architect", []),
        ("diagnosis", "diagnostic-engineer", ["design"]),
        ("develop", "developer", ["diagnosis"]),
        ("tests", "test-engineer", ["develop"]),
        ("security", "security-reviewer", ["develop"]),
        ("performance", "performance-engineer", ["develop"]),
        ("release", "release-reviewer", ["tests", "security", "performance"]),
    ]
    result = dict(
        name=name,
        brief=brief,
        budget=budget,
        nodes=[dict(id=k, role=r, needs=d) for k, r, d in roles],
    )
    validate_args("team-create", result)
    return result
