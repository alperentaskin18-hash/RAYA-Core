"""Inspect committed source and stage one recognized repair in the existing sandbox."""

import ast
import json
import re
from pathlib import Path
from . import development as dev
from .core import digest, require
from .evolution import event
from .index import parse


def impact(p, repo, target, check):
    base = dev.git(repo, "rev-parse", "HEAD").decode().strip()
    listing = (
        dev.git(repo, "ls-tree", "-r", base, "--", "raya", "tests")
        .decode()
        .splitlines()
    )
    rows = {}
    for line in listing:
        meta, path = line.split("\t", 1)
        mode, kind, sha = meta.split()
        if mode != "100644" or not re.fullmatch(r"(?:raya|tests)/[\w/]+\.py", path):
            continue
        check()
        old = p.get("source_graph", path, {})
        if old.get("sha") == sha:
            rows[path] = old
            continue
        require(
            int(dev.git(repo, "cat-file", "-s", sha)) < 1024**2,
            "Source file exceeds analysis limit",
        )
        raw = dev.git(repo, "cat-file", "blob", sha)
        module = path[:-3].replace("/", ".")
        source = raw.decode()
        info = parse(source, module, module.rpartition(".")[0])
        tree = ast.parse(source)
        calls = sorted(
            {
                (n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id)
                for n in ast.walk(tree)
                if isinstance(n, ast.Call)
                and isinstance(n.func, (ast.Name, ast.Attribute))
            }
        )
        row = dict(
            sha=sha,
            module=module,
            imports=info["imports"],
            public=[s[0] for s in info["symbols"] if not s[0].startswith("_")],
            calls=calls[:1500],
        )
        p.put("source_graph", path, row)
        rows[path] = row
    hits = {
        k
        for k, r in rows.items()
        if target in (r["module"].split(".")[-1], *r["public"])
    }
    modules = {rows[k]["module"] for k in hits}
    affected = {
        k
        for k, r in rows.items()
        if modules.intersection(r["imports"]) or target in r["calls"]
    }
    from .studio import CATALOG

    interfaces = {
        op: dict(module=module, permissions=permissions, example_fields=sorted(example))
        for op, (module, permissions, example) in CATALOG.items()
        if op == target or module == target
    }
    return dict(
        registered_interfaces=interfaces,
        revision=base,
        files=len(rows),
        source=sorted(hits),
        dependents=sorted(affected - hits),
        tests=sorted(k for k in hits | affected if k.startswith("tests/")),
    )


def perform(p, op, a, check, emit):
    if op == "engineering-impact":
        with p.transaction():
            return impact(p, Path(__file__).resolve().parents[1], a["target"], check)
    from .studio import epoch

    cfg = p.get("evolution", "config", {})
    require(
        cfg.get("level", 1) >= 3 and cfg.get("epoch") == epoch(p),
        "Isolated development requires reviewed autonomy level 3",
    )
    t = p.get("dev_tasks", a["target"])
    require(
        t
        and t["kind"] == "repair"
        and t["phase"] in ("planning", "paused")
        and t["path"] == "development_targets/percent.py",
        "Only the enrolled clamp repair is supported",
    )
    original = t["original"]
    old = "return max(0, min(99, percent))"
    require(
        original.count(old) == 1 and len(ast.parse(original).body) == 1,
        "Unrecognized source",
    )
    check()
    inputs, oracle = dev.cases("repair")
    baseline, _ = dev.sandbox(original, inputs)
    require(baseline != oracle, "Original defect could not be reproduced")
    candidate = original.replace(old, "return max(0, min(100, percent))")
    # Claim once before worktree creation, even across concurrent HUD instances.
    with p.transaction():
        require(p.get("dev_tasks", t["id"]) == t, "Task changed")
        dev.save(p, t, "testing", "bounded deterministic rule")
    try:
        check()
        dev.test_candidate(
            p, t, json.dumps(dict(base_digest=digest(original), replacement=candidate))
        )
        with p.transaction():
            check()
            require(p.get("dev_tasks", t["id"])["phase"] == "testing", "Task stopped")
            t["metrics"]["baseline_failed_inputs"] = [
                v for v, b, e in zip(inputs, baseline, oracle) if b != e
            ]
            t["plan"] = "Known inclusive clamp bound; restricted input/output oracle"
            event(p, "patch", dict(state="tested", task=t["id"], passed=len(inputs)))
            return dev.save(p, t, "review")
    except BaseException:
        p.put("dev_tasks", t["id"], t)
        dev.cancel(p, t["id"], rollback=True)
        raise
