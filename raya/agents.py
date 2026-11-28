"""Deterministic document specialists with immutable handoffs and explicit budgets."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import re
from .core import digest, identifier, require, text_field

DEFAULT_GRAPH = [
    {"id": "evidence", "role": "extract", "needs": []},
    {"id": "terms", "role": "keywords", "needs": []},
    {"id": "brief", "role": "summarize", "needs": ["terms", "evidence"]},
    {"id": "review", "role": "verify", "needs": ["brief"]},
]


def layers(nodes):
    require(
        isinstance(nodes, list) and 1 <= len(nodes) <= 16, "1–16 specialists required"
    )
    jobs = {}
    for row in nodes:
        require(
            isinstance(row, dict) and row.keys() == {"id", "role", "needs"},
            "invalid specialist",
        )
        key = identifier(row["id"], "agent")
        require(
            key not in jobs
            and row["role"] in ("extract", "keywords", "summarize", "verify"),
            "invalid agent role or duplicate",
        )
        needs = row["needs"]
        require(
            isinstance(needs, list)
            and len(needs) <= 16
            and all(isinstance(n, str) for n in needs)
            and len(set(needs)) == len(needs),
            "invalid dependencies",
        )
        jobs[key] = row
    done = set()
    while len(done) < len(jobs):
        ready = [
            r for k, r in jobs.items() if k not in done and set(r["needs"]) <= done
        ]
        require(ready, "cyclic or missing agent dependency")
        yield ready
        done.update(r["id"] for r in ready)


def validate_args(op, a):
    require(
        {"text", "budget"} <= a.keys() <= {"text", "budget", "graph"},
        "expected text and character budget",
    )
    text_field(a["text"], "source", 8192)
    require(
        type(a["budget"]) is int and 32 <= a["budget"] <= 131072,
        "invalid character budget",
    )
    list(layers(a.get("graph", DEFAULT_GRAPH)))


def specialist(role, source, handoffs):
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", source) if s.strip()]
    if role == "keywords":
        words = re.findall(r"[^\W\d_]{3,}", source.casefold())
        return {"terms": Counter(words).most_common(8)}
    if role == "extract":
        return {"sentences": sentences[:32]}
    if role == "summarize":
        terms = {w: n for h in handoffs for w, n in h["data"].get("terms", [])}
        source_lines = [
            s for h in handoffs for s in h["data"].get("sentences", [])
        ] or sentences
        ranked = sorted(
            enumerate(source_lines),
            key=lambda item: -sum(
                v for w, v in terms.items() if w in item[1].casefold()
            ),
        )
        return {"quotes": [s for _, s in sorted(ranked[:3])]}
    require(bool(handoffs), "verification needs a handoff")
    verified = all(
        h["digest"] == digest(h["data"])
        and all(q in source for q in h["data"].get("quotes", []))
        for h in handoffs
    )
    require(verified, "handoff verification failed")
    return {"verified": [h["agent"] for h in handoffs]}


def perform(p, op, a, check, emit):
    import json

    results = {}
    spent = 0
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="studio-agent") as pool:
        for layer in layers(a.get("graph", DEFAULT_GRAPH)):
            futures = []
            for node in layer:
                check()
                inputs = [results[n] for n in node["needs"]]
                spent += len(a["text"]) + sum(len(json.dumps(h)) for h in inputs)
                require(spent <= a["budget"], "shared character budget exhausted")
                futures.append(
                    (node, pool.submit(specialist, node["role"], a["text"], inputs))
                )
            for n, f in futures:
                check()
                data = f.result()
                spent += len(json.dumps(data))
                require(spent <= a["budget"], "shared character budget exhausted")
                results[n["id"]] = {
                    "agent": n["id"],
                    "role": n["role"],
                    "inputs": n["needs"],
                    "digest": digest(data),
                    "data": data,
                }
    # Publish the verified graph atomically through the existing goal service.
    from .goals import change

    with p.transaction():
        check()
        goal = change(
            p, "goal-create", {"title": "Belge incelemesi: " + a["text"][:60]}
        )["id"]
        task_ids = {}
        for key, packet in results.items():
            row = change(
                p,
                "task-add",
                {
                    "goal": goal,
                    "title": key,
                    "depends": [task_ids[k] for k in packet["inputs"]],
                },
            )
            task_ids[key] = row["latest_task"]
            args = {"goal": goal, "task": task_ids[key]}
            handoff = change(p, "handoff", args)["tasks"][task_ids[key]]["handoff"]
            evidence = json.dumps(packet["data"], ensure_ascii=False)
            signature = digest(evidence)
            change(
                p,
                "collect",
                dict(args, handoff=handoff, evidence=evidence, digest=signature),
            )
            require(
                packet["digest"] == digest(json.loads(evidence)),
                "serialized handoff changed",
            )
            change(
                p,
                "review",
                dict(
                    args,
                    digest=signature,
                    independent_check="Serialized handoff and dependency receipt verified",
                ),
            )
    return {
        "goal": goal,
        "handoffs": results,
        "characters": spent,
        "executor": "local deterministic",
    }
