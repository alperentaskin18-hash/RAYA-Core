"""Bounded relative and civil-time grammars for local notification rules."""

from datetime import datetime, timedelta, time
import re
from uuid import uuid4
from .core import require

DAYS = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]
EN = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def parse(raw, now=None):
    now = now or datetime.now().astimezone()
    text, _, message = raw.partition(": ") if ": " in raw else (raw, "", "")
    text = text.casefold().replace("i\u0307", "i").replace("’", "'").rstrip(".?! ")
    rel = re.fullmatch(
        r"(\d+) (saniye|dakika|saat) sonra (?:hatırlat|bildir)", text
    ) or re.fullmatch(
        r"(?:remind me|notify me) in (\d+) (seconds?|minutes?|hours?)", text
    )
    weekly = False
    if rel:
        scale = (
            1
            if rel[2].startswith(("sec", "san"))
            else 60
            if rel[2].startswith(("min", "dak"))
            else 3600
        )
        delay = int(rel[1]) * scale
        require(1 <= delay <= 31_536_000, "Süre 1 saniye ile bir yıl arasında olmalı")
        at = int(now.timestamp()) + delay
    else:
        m = re.fullmatch(
            r"(bugün|yarın|her \w+)(?: sabah)? saat (\d{1,2})(?::(\d\d))?(?:'[dt][ae])? (?:hatırlat|bildir)",
            text,
        ) or re.fullmatch(
            r"(?:remind me|notify me) (today|tomorrow|every \w+)(?: morning)? at (\d{1,2})(?::(\d\d))?\s*(am|pm)?",
            text,
        )
        if not m:
            return None
        when, hour, minute = m.group(1, 2, 3)
        h = int(hour)
        minute = int(minute or 0)
        mer = m[4] if m.lastindex == 4 else None
        if mer:
            require(1 <= h <= 12, "Geçersiz 12 saat biçimi")
            h = h % 12 + 12 * (mer == "pm")
        require(h < 24 and minute < 60, "Geçersiz saat")
        weekly = when.startswith(("her ", "every "))
        if weekly:
            day = when.split()[1]
            require(day in DAYS + EN, "Geçersiz gün")
            days = ((DAYS + EN).index(day) % 7 - now.weekday()) % 7
        else:
            days = int(when in ("yarın", "tomorrow"))
        # The local C runtime resolves the zone at the target date, including DST.
        target = datetime.combine(now.date() + timedelta(days=days), time(h, minute))
        if weekly and target.timestamp() <= now.timestamp():
            target += timedelta(days=7)
        at = int(target.timestamp())
        require(
            at > now.timestamp() and datetime.fromtimestamp(at) == target,
            "Bu yerel saat geçmişte veya saat değişiminde geçersiz",
        )
    rule = dict(
        name="reminder-" + uuid4().hex[:8],
        kind="reminder",
        message=message or "Hatırlatma",
        at=at,
        interval=0,
        threshold=80,
    )
    if weekly:
        rule["weekly"] = True
    return rule
