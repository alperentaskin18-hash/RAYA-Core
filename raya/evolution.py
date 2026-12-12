"""Profile-local observations, fault knowledge and reversible cache maintenance."""

import platform
import shutil
import time
from datetime import datetime, timezone
from .core import digest, identifier, require

POLICY = dict(level=1, repair_catalog=False)
REPAIR = dict(
    precondition="derived capability index missing or stale",
    effect="rebuild local index",
    permission="profile.cache",
    risk="low",
    verification="read back all registered names and digest",
    rollback="restore previous snapshot in transaction",
    retries=2,
)


def validate_args(op, a):
    if op == "evolution-config":
        require(
            set(a) == set(POLICY)
            and type(a["level"]) is int
            and 0 <= a["level"] <= 4
            and type(a["repair_catalog"]) is bool
            and (not a["repair_catalog"] or a["level"] >= 2),
            "Choose autonomy level and exact cache repair consent",
        )
    elif op in ("evolution-skill", "evolution-use", "evolution-delete"):
        require(set(a) == {"name"}, "Choose a method")
        identifier(a["name"], "method")
    elif op in ("engineering-repair", "engineering-impact"):
        require(set(a) == {"target"}, "Choose a target")
        identifier(a["target"], "target")
    else:
        require(not a, "No parameters accepted")


def category(exc):
    message = str(exc).casefold()
    if isinstance(exc, PermissionError) or any(
        v in message
        for v in (
            "permission",
            "approval",
            "yetki",
            "billing",
            "zero-cost",
            "admission",
        )
    ):
        return "permission"
    if isinstance(exc, (ImportError, FileNotFoundError)) or any(
        v in message for v in ("traineddata", "tesseract", "install", "model klasör")
    ):
        return "dependency"
    if isinstance(exc, MemoryError) or any(
        v in message for v in ("disk", "quota", "bütçe", "budget")
    ):
        return "resources"
    if isinstance(exc, (TimeoutError, ConnectionError)) or "timeout" in message:
        return "timeout"
    if "route" in message or "provider" in message:
        return "provider"
    return "invalid-input" if isinstance(exc, ValueError) else "source-hypothesis"


def record_error(p, request, exc):
    from .studio import CATALOG

    component = (
        request["destination"]
        if request["operation"] == "studio" and request["destination"] in CATALOG
        else request["operation"]
    )
    code = category(exc)
    # Only locally defined error classes and operation names enter long-term knowledge.
    typ = next(
        (
            t.__name__
            for t in (
                PermissionError,
                FileNotFoundError,
                TimeoutError,
                ImportError,
                OSError,
                ValueError,
                RuntimeError,
            )
            if isinstance(exc, t)
        ),
        "Exception",
    )
    key = digest([component, typ, code, platform.system()])
    old = p.get("faults", key, {})
    p.put(
        "faults",
        key,
        dict(
            component=component,
            exception=typ,
            category=code,
            platform=platform.system(),
            count=old.get("count", 0) + 1,
            time=int(time.time()),
            evidence=request["request_id"],
            certainty="observed exception; cause needs verification",
        ),
    )
    trim(p, "faults", 128)


def trim(p, kind, count):
    p.db.execute(
        "DELETE FROM objects WHERE kind=? AND rowid NOT IN (SELECT rowid FROM objects WHERE kind=? ORDER BY rowid DESC LIMIT ?)",
        (kind, kind, count),
    )


def expected():
    from .studio import CATALOG

    return {op: list(perms) for op, (_, perms, _) in sorted(CATALOG.items())}


def observe(p, deep=False):
    import psutil
    from . import engine, cloud

    proc = psutil.Process()
    cached = p.get("evolution", "catalog")
    states = dict(
        p.db.execute(
            "SELECT json_extract(value,'$.state'), count(*) FROM objects WHERE kind='requests' GROUP BY 1"
        )
    )
    routes = {
        alias: dict(
            model=r["model"],
            provider=r["provider"],
            spending=cloud.classification(p, alias, r),
            last=p.get("ai_health", digest(r), {}).get("state", "unknown"),
        )
        for alias, r in engine.config(p)["routes"].items()
    }
    data = dict(
        time=int(time.time()),
        database=p.db.execute(
            "PRAGMA quick_check(1)" if deep else "SELECT 1"
        ).fetchone()[0],
        rss=proc.memory_info().rss,
        ram_available=psutil.virtual_memory().available,
        cpu_percent=psutil.cpu_percent(),
        disk_free=shutil.disk_usage(p.directory).free,
        threads=proc.num_threads(),
        children=len(proc.children()),
        tasks=states,
        routes=routes,
        catalog_valid=cached == expected(),
        microphone="requires explicit device test",
        camera="requires explicit device test",
        offline=engine.config(p)["offline"],
    )
    diagnoses = []

    def finding(component, cause, evidence, repair=None):
        diagnoses.append(
            dict(
                component=component,
                cause=cause,
                evidence=evidence,
                confidence="confirmed",
                repair=repair,
            )
        )

    if not data["catalog_valid"]:
        finding(
            "capabilities",
            "Derived index differs from registered operations",
            "Registry comparison",
            "evolution-repair",
        )
    if data["disk_free"] < 32 * 1024**2:
        finding("storage", "Free disk space below render minimum", data["disk_free"])
    if deep:
        from .dependencies import executable
        from .document_ocr import readiness

        data["tools"] = {
            name: bool(executable(name, p))
            for name in ("tesseract", "ffmpeg", "ffprobe")
        }
        for tool, found in data["tools"].items():
            if not found:
                finding(
                    tool,
                    "Executable unavailable through supported search",
                    False,
                    "install-ffmpeg"
                    if tool.startswith("ff") and platform.system() == "Windows"
                    else None,
                )
        if data["tools"]["tesseract"]:
            try:
                langs = readiness(p)
                if not langs["tur_available"]:
                    finding(
                        "ocr",
                        "Turkish language missing",
                        langs["system_languages"],
                        "install-ocr-tur",
                    )
            except (OSError, ValueError) as exc:
                finding("ocr", "Language inspection failed", type(exc).__name__)
        from . import voice
        from pathlib import Path

        cfg = voice.settings(p)
        if cfg["recognizer"] == "vosk" and not (
            cfg["asr_model"] and Path(cfg["asr_model"]).is_dir()
        ):
            finding(
                "voice",
                "Selected Vosk model directory missing",
                "profile model selection",
            )
    data["diagnoses"] = diagnoses
    return data


def event(p, name, data):
    from uuid import uuid4

    now = int(time.time())
    p.put(
        "evolution_history",
        uuid4().hex,
        dict(
            schema=1,
            time=now,
            day=datetime.fromtimestamp(now, timezone.utc).date().isoformat(),
            kind=name,
            **data,
        ),
    )
    totals = p.get("evolution", "totals", {})
    key = name + "/" + str(data.get("state", "observed"))
    totals[key] = totals.get(key, 0) + 1
    p.put("evolution", "totals", totals)
    day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
    daily = p.get("evolution_days", day, {})
    daily[key] = daily.get(key, 0) + 1
    p.put("evolution_days", day, daily)
    trim(p, "evolution_days", 90)
    trim(p, "evolution_history", 256)


def repair(p, check, automatic=False):
    from .studio import epoch

    now = time.time()
    with p.transaction():
        check()
        if automatic:
            cfg = p.get("evolution", "config", POLICY)
            require(
                cfg["level"] >= 2
                and cfg["repair_catalog"]
                and cfg.get("epoch") == epoch(p),
                "Cache repair authorization expired",
            )
        circuit = p.get("evolution", "retry", {})
        require(
            circuit.get("failures", 0) < 3 and now >= circuit.get("after", 0),
            "Repair circuit open or cooling down",
        )
        previous = p.get("evolution", "catalog")
        target = expected()
        if previous == target:
            return dict(state="healthy", verified=True)
        history = p.get("evolution", "knowledge", {})
        old = history.get("successes", 0)
        p.db.execute("SAVEPOINT repairing")
        try:
            p.put("evolution", "catalog", target)
            check()
            require(
                p.get("evolution", "catalog") == expected(), "Cache verification failed"
            )
        except BaseException as exc:
            p.db.execute("ROLLBACK TO repairing")
            p.db.execute("RELEASE repairing")
            from .engine import Cancelled

            if isinstance(exc, Cancelled):
                raise
            n = circuit.get("failures", 0) + 1
            p.put(
                "evolution", "retry", dict(failures=n, after=now + min(300, 2**n * 10))
            )
            result = dict(
                state="rolled_back",
                verified=False,
                previous_restored=p.get("evolution", "catalog") == previous,
            )
        else:
            p.db.execute("RELEASE repairing")
            p.put("evolution", "previous", dict(value=previous, applied=digest(target)))
            p.put("evolution", "knowledge", dict(successes=old + 1, last=int(now)))
            p.drop("evolution", "retry")
            result = dict(state="verified", verified=True, previous_successes=old)
        event(
            p,
            "repair",
            dict(
                defect="catalog mismatch",
                before=digest(previous),
                after=digest(p.get("evolution", "catalog")),
                **result,
            ),
        )
    return result


def tick(p):
    from .studio import epoch

    cfg = p.get("evolution", "config", POLICY)
    if not cfg["level"]:
        return 60
    data = observe(p)
    with p.transaction():
        p.put("evolution", "health", data)
    circuit = p.get("evolution", "retry", {})
    if (
        not data["catalog_valid"]
        and cfg["level"] >= 2
        and cfg["repair_catalog"]
        and cfg.get("epoch") == epoch(p)
        and circuit.get("failures", 0) < 3
        and time.time() >= circuit.get("after", 0)
    ):
        repair(p, lambda: None, True)
    return (
        90 if data["ram_available"] < 512 * 1024**2 or data["cpu_percent"] > 80 else 30
    )


def report(p):
    from .worker_health import inspect

    from . import engine, cloud

    cfg = engine.config(p)
    budget = dict(
        strict=cloud.strict(p),
        token_limit=cfg["budget"],
        automatic_paid_fallback=False if cloud.strict(p) else None,
    )
    costs = p.db.execute(
        "SELECT count(*), count(json_extract(value,'$.reported_cost_usd')), sum(json_extract(value,'$.reported_cost_usd')) FROM objects WHERE kind='cloud_reservations'"
    ).fetchone()
    budget.update(attempts=costs[0], reported=costs[1], reported_usd=costs[2])
    events = sorted(
        p.all("evolution_history").values(), key=lambda e: e["time"], reverse=True
    )
    days = {}
    for row in events:
        days[row["day"]] = days.get(row["day"], 0) + 1
    return dict(
        budgets=budget,
        workers=inspect(p),
        autonomy=p.get("evolution", "config", POLICY),
        health=p.get("evolution", "health", {}),
        repair=REPAIR,
        faults=[dict(id=k, **v) for k, v in p.all("faults").items()],
        recent=events[:15],
        retained_daily_counts=days,
        daily_outcomes=p.all("evolution_days"),
        cumulative_outcomes=p.get("evolution", "totals", {}),
        knowledge=p.get("evolution", "knowledge", {}),
        methods=list(p.all("evolution_methods")),
        engineering={k: v["phase"] for k, v in p.all("dev_tasks").items()},
    )


def perform(p, op, a, check, emit):
    from .studio import epoch

    if op == "evolution-capabilities":
        return capabilities(p)
    if op == "evolution-config":
        with p.transaction():
            check()
            p.put("evolution", "config", dict(a, epoch=epoch(p)))
            worker = p.get("autonomy", "config")
            if worker and a["level"] < worker["level"]:
                p.put("autonomy", "config", dict(worker, level=0, state="stopped"))
            p.drop("evolution", "retry")
            event(p, "config", dict(level=a["level"]))
        return a
    if op == "evolution-repair":
        return repair(p, check)
    if op == "evolution-undo":
        with p.transaction():
            check()
            prev = p.get("evolution", "previous")
            require(
                prev and digest(p.get("evolution", "catalog")) == prev["applied"],
                "No unchanged repair to undo",
            )
            if prev["value"] is None:
                p.drop("evolution", "catalog")
            else:
                p.put("evolution", "catalog", prev["value"])
            p.drop("evolution", "previous")
            p.put("evolution", "config", dict(POLICY))
            event(p, "rollback", dict(state="restored"))
        return dict(state="restored")
    if op.startswith("engineering-"):
        from .engineering import perform as run

        return run(p, op, a, check, emit)
    if op in ("evolution-skill", "evolution-use", "evolution-delete"):
        return method(p, op, a["name"], check)
    data = observe(p, True)
    with p.transaction():
        check()
        p.put("evolution", "health", data)
    return report(p)


def method(p, op, name, check):
    # A learned method can only invoke a fixed, read-only host implementation.
    options = {
        "health": ("evolution-health", observe),
        "capabilities": ("evolution-health", expected),
    }
    require(name in options, "Supported method: health or capabilities")
    with p.transaction():
        check()
        if op == "evolution-delete":
            p.drop("evolution_methods", name)
            return dict(removed=name)
        basis, fn = options[name]

        def sample():
            return fn(p) if name == "health" else fn()

        if op == "evolution-skill":
            n = p.db.execute(
                "SELECT count(*) FROM objects WHERE kind='requests' AND json_extract(value,'$.operation')='studio' AND json_extract(value,'$.destination')=? AND json_extract(value,'$.state')='completed'",
                (basis,),
            ).fetchone()[0]
            require(n >= 2, "Two successful reviewed health checks required")
            output = sample()
            require(
                isinstance(output, dict) and bool(output), "Method verification failed"
            )
            draft = dict(
                name=name,
                version=1,
                description="Read local " + name,
                instructions="Read the current local observation.",
                inputs={"type": "object", "properties": {}},
                outputs={"type": "object"},
                permissions=["profile.read"],
                dependencies=["raya"],
                tests={"sample_nonempty": True},
                source="built-in verified receipts",
                license="Apache-2.0",
                evidence_count=n,
            )
            p.put("evolution_methods", name, draft)
            return draft
        require(
            p.get("evolution_methods", name),
            "Review and activate this local method first",
        )
        return sample()


def capabilities(p):
    """Availability carries an observation source; privileged probes run only on request."""
    from . import engine, cloud, studio
    from .dependencies import executable
    from importlib.util import find_spec

    observations = {}
    sql = """SELECT json_extract(value,'$.destination'),json_extract(value,'$.state'),count(*)
           FROM objects WHERE kind='requests' AND json_extract(value,'$.operation')='studio'
           GROUP BY 1,2"""
    for op, state, count in p.db.execute(sql):
        observations.setdefault(op, {})[state] = count
    tools = {
        tool: bool(executable(tool, p)) for tool in ("ffmpeg", "ffprobe", "tesseract")
    }
    requirements = {
        "document-ocr": "tesseract",
        "ocr": "tesseract",
        "stickman": "ffmpeg",
        "cinema": "ffmpeg",
        "shorts": "ffmpeg",
        "project-render": "ffmpeg",
    }
    result = {}
    for op, (mod, perms, _) in studio.CATALOG.items():
        dep = requirements.get(op)
        available = (
            "requires consent and physical test"
            if op in ("camera", "gesture", "input", "screen", "gemini-live")
            else "requires runtime check"
        )
        if dep and not tools[dep]:
            available = "missing " + dep
        obs = observations.get(op, {})
        result[op] = dict(
            installed=find_spec("raya." + mod) is not None,
            configured=bool(tools[dep]) if dep else None,
            available=available,
            authorized="separate request required",
            tested=bool(obs.get("completed")),
            completed=obs.get("completed", 0),
            failed=obs.get("failed", 0),
        )
    routes = {}
    for name, route in engine.config(p)["routes"].items():
        last = p.get("ai_health", digest(route), {})
        routes[name] = dict(
            provider=route["provider"],
            model=route["model"],
            configured=True,
            offline=engine.config(p)["offline"],
            catalog=p.get("cloud_catalog", name, {}).get("state"),
            eligible_now=not engine.config(p)["offline"]
            and cloud.eligible(p, name, route, {"max_output_tokens": 1}),
            spending=cloud.classification(p, name, route),
            tested_inference=last.get("tested_inference", False),
            health=last.get("state", "unknown"),
        )
    return dict(operations=result, routes=routes)
