"""Owner-activated, crash-resumable source evolution. No shell commands from models."""

import argparse
import json
import os
from pathlib import Path
import shutil
import time
import uuid

import psutil

from . import development as dev, engineering, evolution_code as code, studio
from .core import Profile, digest, require

LIMITS = {
    # default, minimum, hard maximum
    "seconds": (300, 30, 900), "tokens": (12288, 4096, 12288),
    "threads": (2, 1, 8), "memory_mb": (2048, 1024, 8192),
    "free_mb": (512, 128, 8192), "disk_mb": (1024, 256, 16384),
    "cpu": (85, 10, 100), "idle": (180, 0, 7200), "interval": (360, 5, 1440),
}
DEFAULT = {k: v[0] for k, v in LIMITS.items()}
FINAL = {"proposed", "tested", "clean", "analysis", "failed", "rolled_back"}


def now():
    return int(time.time())


def head(repo):
    return dev.git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()


def control(p, action, level=None, targets=None, **limits):
    with p.transaction():
        old = p.get("autonomy", "config", {"level": 0})
        if action == "start":
            require(type(level) is int and level in range(5), "invalid level")
            targets = targets or (list(code.TARGETS) if level in (1, 4) else ["weather", "percent"])
            require(len(set(targets)) == len(targets) and set(targets) <= code.TARGETS.keys()
                    and (level != 2 or "lines" not in targets),
                    "target not authorized")
            for key, value in limits.items():
                require(type(value) is int and LIMITS[key][1] <= value <= LIMITS[key][2], "invalid limit")
            cfg = dict(DEFAULT | limits, level=level, targets=targets, epoch=studio.epoch(p),
                       state="running" if level else "stopped", due=0)
        else:
            require(action in ("pause", "stop"), "invalid control")
            cfg = dict(old, state="paused" if action == "pause" else "stopped")
            if action == "stop":
                cfg["level"] = 0
        cfg["generation"] = uuid.uuid4().hex
        p.put("autonomy", "config", cfg)
        return cfg


def config(p):
    cfg = p.get("autonomy", "config", dict(level=0, state="stopped"))
    if cfg.get("epoch", 0) != studio.epoch(p):
        return dict(cfg, state="revoked", level=0)
    return cfg


class Suspended(Exception):
    pass


def idle_seconds():
    if os.name != "nt":
        return -1
    import ctypes
    from ctypes import wintypes

    class LastInput(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]

    data = LastInput(ctypes.sizeof(LastInput), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(data)):
        return -1
    return ((ctypes.windll.kernel32.GetTickCount() - data.tick) & 0xffffffff) // 1000


def tick(p, repo=code.ROOT):
    cfg = config(p)
    if cfg["state"] != "running" or cfg["due"] > now():
        return cfg
    if idle_seconds() < cfg["idle"]:
        return dict(state="waiting_for_idle")
    if os.name == "nt":
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    result = cycle(p, repo, background=True)
    if result.get("state") == "busy":
        return result
    with p.transaction():
        if config(p) == cfg:
            pending = any(j["phase"] == "queued" and j["base"] == result.get("base")
                          for j in p.all("coding_jobs").values())
            soon = pending or result.get("phase") == "deferred"
            cfg["due"] = now() + (300 if soon else cfg["interval"] * 60)
            p.put("autonomy", "config", cfg)
            p.put("autonomy", "last_tick", dict(at=now(), state=result.get("state", result.get("phase"))))
    return result


def wait_idle(p):
    """One HUD launch waits for an idle window. Scheduled ticks need no resident HUD."""
    cfg = config(p)
    while cfg["state"] == "running" and cfg == config(p):
        idle = idle_seconds()
        if idle < 0:
            return dict(state="BLOCKED", stage="idle")
        if idle >= cfg["idle"]:
            return tick(p)
        time.sleep(5)
    return dict(state="stopped")


def resources(repo):
    process = psutil.Process()
    return dict(cpu_percent=psutil.cpu_percent(0.15), ram_mb=process.memory_info().rss // 2**20,
                available_mb=psutil.virtual_memory().available // 2**20,
                disk_free_mb=shutil.disk_usage(repo).free // 2**20)


def score(p, job, success):
    key = job["model"] + "/" + job["kind"]
    stats = p.get("coding_scores", key, dict(passed=0, runs=0))
    stats.update(passed=stats["passed"] + int(success), runs=stats["runs"] + 1)
    p.put("coding_scores", key, stats)


def work(p, repo, cfg, job, check, remote=None):
    name = job["target"]
    path, symbol, _, kind = code.TARGETS[name]

    def save(phase, **fields):
        job.update(phase=phase, updated=now(), **fields)
        p.put("coding_jobs", job["id"], job)

    for key in ("error", "stage"):
        job.pop(key, None)
    save("analyzing")
    graph = engineering.impact(p, repo, symbol, check)
    require(graph["revision"] == job["base"], "base changed")
    _, original, _ = code.source(repo, job["base"], name)
    job.update(files=graph["files"], affected=len(graph["dependents"]), tests=graph["tests"][:8],
               original_digest=digest(original))
    check()
    save("sandbox")
    # Even an unimplemented feature must not mask a missing sandbox.
    require(dev.sandbox("def solve(x): return x", [7])[0] == [7], "no isolation")
    if name == "lines" and original.strip().endswith("raise NotImplementedError"):
        inputs, expected = code.probes(name)
        baseline = dict(total=len(inputs), failed=len(inputs), examples=[
            dict(input=i, expected=e) for i, e in zip(inputs[:4], expected[:4])])
    else:
        baseline = code.evaluate(name, original)
    job["baseline"] = baseline
    if not baseline["failed"]:
        save("clean")
        return
    job["plan"] = f"{kind} {symbol} in {path}, reproduce {baseline['failed']} differences, verify {baseline['total']} probes"
    if cfg["level"] == 1:
        save("analysis")
        return
    require(cfg["level"] >= (3 if kind == "feature" else 2), "level denied")
    previous = p.get("coding_methods", name, {})
    job["research"] = code.research(p, name)
    method = previous.get("hint", "")
    if job["research"]["terms"]:
        method += " Reference terms: " + ", ".join(job["research"]["terms"])
    if "candidate" in job:
        require(digest(job["candidate"]) == job["candidate_digest"], "checkpoint changed")
        code.canonical(name, job["candidate"])
    else:
        save("routing")
        model = remote.model if remote else code.local_model(p, kind, cfg["memory_mb"])
        job["model"] = model
    while "candidate" not in job and job["rounds"] < 3 and job["reserved"] + 4096 <= cfg["tokens"]:
        remaining = check()
        text = code.prompt(p, name, original, baseline, job.get("feedback", ""), method)
        require(len(text.encode()) < 3000, "context too large")
        # Persist before spending, including across power loss or a lost response.
        save("generating", rounds=job["rounds"] + 1, reserved=job["reserved"] + 4096)
        started = time.monotonic()
        if remote:
            raw, used = remote.generate(text, remaining)
        else:
            raw, used = code.generate(model, text, remaining, cfg["threads"])
        require(type(used) is int and 0 < used <= 4096, "usage invalid")
        job["tokens"] += used
        record = dict(tokens=used, latency_ms=int((time.monotonic()-started)*1000))
        job["attempts"].append(record)
        save("testing")
        check()
        try:
            candidate = code.replacement(name, original, baseline, raw)
            result = code.evaluate(name, candidate)
            record["test"] = result
            if result["failed"]:
                job["feedback"] = json.dumps(result["examples"], ensure_ascii=False)
                raise ValueError("test failed")
        except (ValueError, SyntaxError, TypeError, RecursionError):
            score(p, job, False)
            if "test" not in record:
                job["feedback"] = "Rejected syntax or execution. Use only plain Python and the original signature."
            record["status"] = "rejected"
            save("retry")
            continue
        record["status"] = "passed"
        score(p, job, True)
        save("verifying", candidate=candidate, candidate_digest=digest(candidate), result=result)
        break
    if "candidate" not in job:
        save("failed")
        return
    check()
    verification = code.evaluate(name, job["candidate"])
    require(verification["failed"] == 0, "verification failed")
    job["verification"] = verification
    with p.transaction():
        check()
        require(head(repo) == job["base"], "base changed")
        if cfg["level"] >= 3:
            sha = code.proposal(repo, job, job["candidate"])
            job.update(commit=sha, branch="proposals/" + job["id"])
            if cfg["level"] == 4:
                job["draft"] = dict(title=f"RAYA {kind} · {name}", head=job["branch"],
                                    body=f"{job['plan']}\nVerified against {job['base']}. Human review required.")
        p.put("coding_methods", name, dict(hint=code.method_hint(job["candidate"]), verified=job["candidate_digest"]))
        save("proposed" if "commit" in job else "tested")
        from .skill_lab import remember_verified
        remember_verified(p, job)


def cycle(p, repo=code.ROOT, remote=None, background=False, *, deadline=None, cancelled=None):
    cfg = config(p)
    if cfg["state"] != "running" or not cfg["level"]:
        return cfg
    started = time.monotonic()
    lease = uuid.uuid4().hex
    with p.transaction():
        old = p.get("autonomy", "lease", {})
        if old.get("until", 0) > now():
            return dict(state="busy")
        p.put("autonomy", "lease", dict(owner=lease, until=now()+cfg["seconds"]+90))
    job = None
    stage = "preflight"

    def check():
        if background and idle_seconds() < cfg["idle"]:
            raise Suspended
        remaining = int(cfg["seconds"] - (time.monotonic()-started))
        if deadline is not None:
            remaining = min(remaining, int(deadline - time.time()))
        if cancelled is not None and cancelled():
            raise Suspended
        if remaining < 1 or config(p) != cfg or p.get("autonomy", "lease", {}).get("owner") != lease:
            raise Suspended
        return remaining

    try:
        if deadline is not None or cancelled is not None:
            check()
        base = head(repo)
        prior = list(p.all("coding_jobs").values())
        queue = []
        for name in cfg["targets"]:
            kind = code.TARGETS[name][3]
            matches = [j for j in prior if j["target"] == name and j["base"] == base]
            if any(j["phase"] in FINAL and not (
                    j["phase"] == "analysis" and cfg["level"] > 1
                    or j["phase"] == "tested" and cfg["level"] >= 3) for j in matches):
                continue
            pending = next((j for j in matches if j["phase"] not in FINAL and j["level"] == cfg["level"]), None)
            queue.append(pending or dict(id=digest([base, name])[:32] if remote else uuid.uuid4().hex, target=name, kind=kind, base=base,
                          level=cfg["level"], phase="queued", rounds=0, tokens=0, reserved=0,
                          attempts=[], usd=0, updated=now()))
        def priority(j):
            evidence = code.research(p, j["target"])
            return (j["phase"] == "BLOCKED", j["kind"] != "repair", -evidence["observed_faults"],
                    j["target"] != "weather", -evidence["related_projects"])

        queue.sort(key=priority)
        for item in queue:
            p.put("coding_jobs", item["id"], item)
        if not queue:
            return dict(state="idle", base=base)
        job = queue[0]
        job["resources"] = resources(repo)
        res = job["resources"]
        if res["cpu_percent"] > cfg["cpu"] or res["available_mb"] < cfg["free_mb"] or res["disk_free_mb"] < cfg["disk_mb"]:
            raise Suspended
        check()
        work(p, repo, cfg, job, check, remote)
    except Suspended:
        if job:
            job.update(phase="deferred")
    except Exception as exc:
        if not job:
            return dict(state="BLOCKED", stage=stage, error=type(exc).__name__)
        job.update(stage=job["phase"], phase="BLOCKED", error=type(exc).__name__)
    finally:
        with p.transaction():
            if p.get("autonomy", "lease", {}).get("owner") == lease:
                if job:
                    job.update(updated=now(), seconds=round(time.monotonic()-started, 2))
                    p.put("coding_jobs", job["id"], job)
                p.drop("autonomy", "lease")
    return public(job) if job else dict(state="deferred")


def public(job):
    return {k: v for k, v in job.items() if k != "candidate"}


def rollback(p, ident, repo=code.ROOT):
    with p.transaction():
        job = p.get("coding_jobs", ident)
        require(job and job["phase"] in ("tested", "proposed"), "no rollback available")
        if job.get("commit"):
            ref = "refs/heads/proposals/" + ident
            require(("branch " + ref).encode() not in dev.git(repo, "worktree", "list", "--porcelain"),
                    "proposal checked out")
            dev.git(repo, "update-ref", "-d", ref, job["commit"])
        job["phase"] = "rolled_back"
        job.pop("candidate", None)
        p.put("coding_jobs", ident, job)
        p.drop("coding_methods", job["target"])
        return public(job)


def status(p):
    return dict(config=config(p), lease=p.get("autonomy", "lease"),
                jobs=[public(j) for j in p.all("coding_jobs").values()])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "pause", "stop", "once", "tick", "wait", "status", "rollback"))
    parser.add_argument("--profile", default=os.environ.get("RAYA_PROFILE", Path.home() / ".raya"))
    parser.add_argument("--level", type=int)
    parser.add_argument("--targets", nargs="+", choices=code.TARGETS)
    parser.add_argument("--id")
    for key, value in DEFAULT.items():
        parser.add_argument("--" + key.replace("_", "-"), type=int, default=value)
    args = parser.parse_args()
    p = Profile(args.profile)
    if args.action == "wait":
        result = wait_idle(p)
    elif args.action == "tick":
        result = tick(p)
    elif args.action == "once":
        result = cycle(p)
    elif args.action == "status":
        result = status(p)
    elif args.action == "rollback":
        result = rollback(p, args.id)
    else:
        result = control(p, args.action, args.level, args.targets,
                         **{key: getattr(args, key) for key in DEFAULT})
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
