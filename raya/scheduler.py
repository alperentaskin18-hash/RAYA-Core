"""Persistent, notification-only rules. Observations and delivery commit together."""

import queue
import threading
import time
import sqlite3
from uuid import uuid4
from .core import Profile, identifier, require, text_field


def validate_args(op, a):
    if op == "schedule-remove":
        require(a.keys() == {"name"}, "rule name required")
    else:
        require(
            set(a) - {"weekly"}
            == {"name", "message", "kind", "at", "interval", "threshold"}
            and (
                "weekly" not in a
                or (
                    a["weekly"] is True
                    and a["kind"] == "reminder"
                    and a["interval"] == 0
                )
            ),
            "invalid rule fields",
        )
        text_field(a["message"], "notification", 160)
        require(
            a["kind"]
            in ("reminder", "deadline", "ram", "task-verified", "backup-review"),
            "invalid trigger",
        )
        require(
            type(a["at"]) is int and 0 <= a["at"] <= 4_102_444_800,
            "invalid UTC timestamp",
        )
        require(
            type(a["interval"]) is int
            and (a["interval"] == 0 or 10 <= a["interval"] <= 31_536_000),
            "invalid recurrence",
        )
        if a["kind"] == "backup-review":
            require(
                a["interval"] >= 86400 and a["name"] == "backup-review",
                "Only one daily or slower backup review is supported",
            )
        require(
            type(a["threshold"]) is int and 1 <= a["threshold"] <= 100,
            "invalid resource threshold",
        )
    identifier(a["name"], "rule name")


def perform(p, op, a, check, emit):
    with p.transaction():
        check()
        if op == "schedule-remove":
            require(p.get("schedules", a["name"]), "unknown schedule")
            p.drop("schedules", a["name"])
            return {"removed": a["name"]}
        require(
            not p.get("schedules", a["name"]) and len(p.all("schedules")) < 64,
            "duplicate rule or rule limit",
        )
        p.put(
            "schedules", a["name"], dict(a, enabled=True, edge=False, seen=completed(p))
        )
    return {"schedule": a["name"]}


def completed(p):
    return p.db.execute(
        "SELECT count(*) FROM objects,json_each(objects.value,'$.tasks') AS task WHERE kind='goals' AND json_extract(task.value,'$.state')='verified'"
    ).fetchone()[0]


def tick(p, now=None, ram=None):
    now = int(time.time()) if now is None else now
    delivered = []
    if not p.db.execute(
        "SELECT 1 FROM objects WHERE kind='schedules' LIMIT 1"
    ).fetchone():
        return delivered
    with p.transaction():
        for key, rule in p.all("schedules").items():
            if not rule["enabled"] or now < rule["at"]:
                continue
            if rule["kind"] == "ram":
                if ram is None:
                    import psutil

                    ram = psutil.virtual_memory().percent
                high = ram >= rule["threshold"]
                if high == rule["edge"]:
                    continue
                rule["edge"] = high
                if not high:
                    p.put("schedules", key, rule)
                    continue
            elif rule["kind"] == "task-verified":
                n = completed(p)
                if n == rule["seen"]:
                    continue
                increased = n > rule["seen"]
                rule["seen"] = n
                if not increased:
                    p.put("schedules", key, rule)
                    continue
            elif rule.get("weekly"):
                from datetime import datetime, timedelta

                old = datetime.fromtimestamp(rule["at"])
                next_date = old + timedelta(
                    weeks=max(
                        1, (datetime.fromtimestamp(now).date() - old.date()).days // 7
                    )
                )
                if next_date.timestamp() <= now:
                    next_date += timedelta(weeks=1)
                rule["at"] = int(next_date.timestamp())
            elif rule["interval"]:
                step = rule["interval"]
                rule["at"] += ((now - rule["at"]) // step + 1) * step
            else:
                rule["enabled"] = False
            hours = p.get("quiet_hours", "active", {})
            h = time.localtime(now).tm_hour
            start, end = hours.get("start", 0), hours.get("end", 0)
            muted = start <= h < end if start <= end else h >= start or h < end
            msg = dict(
                time=now,
                rule=key,
                message=rule["message"],
                category=rule["kind"],
                read=False,
                quiet=muted,
            )
            if rule["kind"] == "backup-review":
                from . import studio

                pending = p.get("requests", rule.get("last_request", ""), {})
                if pending.get("state") not in ("pending", "in_progress"):
                    proposal = studio.plan(
                        p,
                        "backup-create-export",
                        {"name": "snapshot-" + uuid4().hex[:12]},
                    )
                    rule["last_request"] = proposal["id"]
                msg["message"] = (
                    "Yedekleme için onay bekleniyor · " + rule["last_request"]
                )
            p.put("notifications", uuid4().hex, msg)
            delivered.append(msg)
            p.put("schedules", key, rule)
        p.db.execute(
            "DELETE FROM objects WHERE kind='notifications' AND rowid NOT IN (SELECT rowid FROM objects WHERE kind='notifications' ORDER BY rowid DESC LIMIT 128)"
        )
    return delivered


class Scheduler:
    def __init__(self, directory):
        self.stop = threading.Event()
        self.messages = queue.Queue(32)
        self.thread = threading.Thread(
            target=self.run, args=(directory,), name="raya-reminders"
        )
        self.thread.start()
        from .cloud import catalog_worker

        self.catalog_thread = threading.Thread(
            target=catalog_worker,
            args=(directory, self.stop),
            name="raya-model-catalog",
        )
        self.catalog_thread.start()

    def run(self, directory):
        p = Profile(directory)
        try:
            p.db.execute("PRAGMA busy_timeout=100")
            next_health = time.monotonic() + 4
            while not self.stop.wait(1):
                try:
                    if time.monotonic() >= next_health:
                        from .evolution import tick as health_tick

                        next_health = time.monotonic() + 60
                        try:
                            next_health = time.monotonic() + health_tick(p)
                        except (ValueError, OSError) as exc:
                            from .evolution import record_error

                            with p.transaction():
                                record_error(
                                    p,
                                    {
                                        "operation": "studio",
                                        "destination": "evolution-health",
                                        "request_id": "hud-health-tick",
                                    },
                                    exc,
                                )
                    for msg in tick(p):
                        if not msg.get("quiet") and not self.messages.full():
                            self.messages.put_nowait(msg["message"])
                except sqlite3.OperationalError:
                    continue
        finally:
            p.db.close()

    def close(self):
        self.stop.set()
        self.thread.join()
        self.catalog_thread.join()
