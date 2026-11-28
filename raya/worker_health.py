"""Heartbeat observation for reviewed Studio jobs; replay is restricted to read-only checks."""

import os
import time
from .core import require, identifier
from .evolution import trim

READ_ONLY = {"dependency-check", "ocr-check", "evolution-health"}


def lease(p, request):
    import psutil

    return dict(
        request=request["request_id"],
        operation=request["destination"],
        pid=os.getpid(),
        started=psutil.Process().create_time(),
        beat=time.time(),
    )


def status(row, now):
    import psutil

    try:
        if abs(psutil.Process(row["pid"]).create_time() - row["started"]) > 0.01:
            return "exited"
    except psutil.NoSuchProcess:
        return "exited"
    except psutil.AccessDenied:
        return "unknown"
    return "unconfirmed" if now - row["beat"] > 45 else "running"


def inspect(p):
    return {
        k: dict(
            operation=row["operation"],
            state=status(row, time.time()),
            restartable=row["operation"] in READ_ONLY,
        )
        for k, row in p.all("worker_leases").items()
    }


def validate_args(op, a):
    require(set(a) == {"request"}, "Review the stopped worker")
    identifier(a["request"], "request")


def perform(p, op, a, check, emit):
    from . import studio

    key = a["request"]
    with p.transaction():
        check()
        row = p.get("worker_leases", key)
        req = p.get("requests", key)
        require(
            row
            and req
            and req["state"] == "in_progress"
            and req["destination"] == row["operation"]
            and req["operation"] == "studio"
            and row["operation"] in READ_ONLY
            and status(row, time.time()) == "exited",
            "Only exited observation workers may be recovered",
        )
        origin = p.get("worker_origins", key, key)
        attempts = p.get("worker_retries", origin, {})
        require(
            attempts.get("count", 0) < 2 and time.time() >= attempts.get("after", 0),
            "Retry budget exhausted or cooling down",
        )
        req.update(state="failed", error="Observation worker exited")
        p.put("requests", key, req)
        p.drop("worker_leases", key)
        next_req = studio.plan(p, row["operation"], req["content"])
        p.put("worker_origins", next_req["id"], origin)
        p.put(
            "worker_retries",
            origin,
            dict(count=attempts.get("count", 0) + 1, after=time.time() + 30),
        )
        return dict(state="review", approval=next_req)
