"""Explicit bilingual grammars. Unmatched input is never converted into a demo."""

import datetime as dt
import re
from uuid import uuid4
from . import studio
from .core import require


def interpret(p, text, now=None):
    raw = text.strip()
    lower = raw.lower().replace("i\u0307", "i")
    if lower.startswith(("tanıyı sor:", "ask diagnosis:")):
        from . import cloud, engine
        import json

        route, sep, key = raw.partition(":")[2].partition("|")
        route, key = route.strip(), key.strip()
        require(
            sep and cloud.strict(p) and route in engine.config(p)["routes"],
            "Doğrulanmış rota | hata kimliği gerekli",
        )
        row = p.get("faults", key)
        require(row, "Hata kaydı bulunamadı")
        public = {
            k: row[k]
            for k in (
                "component",
                "exception",
                "category",
                "platform",
                "count",
                "certainty",
            )
        }
        return engine.prepare(
            p,
            dict(
                route=route,
                prompt=json.dumps(
                    dict(
                        question="Explain likely causes and independent verification; advice only.",
                        observation=public,
                    ),
                    ensure_ascii=False,
                ),
                task_kind="reasoning",
            ),
        )
    if lower in ("neler yapabilirsin", "what can you do?"):
        return studio.plan(p, "evolution-capabilities", {})
    if lower in (
        "check your system for errors",
        "system health",
        "raya, check your system for errors",
        "sistem sağlığını denetle",
        "sistemi denetle",
    ):
        return studio.plan(p, "evolution-health", {})
    if lower in (
        "evrim durumu",
        "evolution status",
        "what tasks are you currently working on?",
    ):
        from .evolution import report

        return report(p)
    if lower.startswith(("canlı ses ", "live voice ")):
        from .live_session import proposal

        parts = raw.split()
        with_context = parts[-1].lower() in ("bağlamlı", "context")
        if with_context:
            parts.pop()
        require(3 <= len(parts) <= 5, "Canlı ses ROTA [saniye] [ses]")
        return proposal(
            p,
            parts[2],
            int(parts[3]) if len(parts) > 3 else 30,
            parts[4] if len(parts) > 4 else "Aoede",
            with_context=with_context,
        )
    if lower in ("yöntemleri öner", "suggest workflows"):
        from .methods import suggestions

        return suggestions(p)
    if lower.startswith(("yöntem oluştur ", "learn workflow ")):
        from .methods import propose as workflow_proposal

        return workflow_proposal(p, raw.split()[-1])
    if lower.startswith(("düzeltmeyle sor:", "ask with correction:")):
        from .context import prepare
        import json

        key, sep, prompt = raw.partition(":")[2].partition("|")
        rule = p.get("corrections", key.strip())
        require(sep and rule and prompt.strip(), "Düzeltme adı | soru")
        return prepare(
            p,
            json.dumps(
                dict(question=prompt, approved_preference=rule["revisions"][-1]),
                ensure_ascii=False,
            ),
        )
    if lower.startswith(("hafızamla sor:", "ask with memory:")):
        from . import context

        query, sep, ask = raw.partition(":")[2].partition("|")
        require(sep and query.strip() and ask.strip(), "Hafıza araması | soru")
        rows = context.search(p, query.strip())
        require(rows, "Onaylanmış ilgili hafıza kaydı yok")
        import json

        prompt = json.dumps(
            dict(
                question=ask.strip(),
                approved_memory=[r["text"][:400] for r in list(rows.values())[:4]],
            ),
            ensure_ascii=False,
        )
        return context.prepare(p, prompt, stream=True)
    speech = re.fullmatch(
        r"(?:create a chart using|grafik çiz) ([a-zçğıöşü0-9 ,]+)", lower
    )
    if speech:
        words = {
            "one": 1,
            "two": 2,
            "three": 3,
            "four": 4,
            "five": 5,
            "six": 6,
            "seven": 7,
            "eight": 8,
            "nine": 9,
            "ten": 10,
            "twelve": 12,
            "bir": 1,
            "iki": 2,
            "üç": 3,
            "yedi": 7,
            "on iki": 12,
        }
        t = speech[1].replace("on iki", "12").replace(",", " ").split()
        if all(w.isdecimal() or w in words or w in ("and", "ve") for w in t):
            vals = [str(words.get(w, w)) for w in t if w not in ("and", "ve")]
            if vals:
                return interpret(p, "Grafik çiz: " + ", ".join(vals), now)
    if lower.startswith(("görseli sor:", "ask image:")):
        from . import engine, files, cloud

        require(cloud.strict(p), "Sıkı harcama politikası gerekli")
        parts = [v.strip() for v in raw.partition(":")[2].split("|", 2)]
        require(len(parts) == 3, "ROTA | DOSYA | SORU")
        route, name, prompt = parts
        return engine.prepare(
            p,
            dict(
                route=route,
                prompt=prompt,
                image=dict(file=name, sha256=files.imported_digest(p, name)),
            ),
        )
    if lower.startswith(("hafızamda ", "recall ")):
        from .context import search

        return {"memory": search(p, raw.split(maxsplit=1)[1])}
    if lower == "/core" or lower.startswith("/core "):
        from .core_commands import interpret as core_command

        return core_command(p, raw)
    if lower.startswith(("hedef oluştur:", "create goal:", "not al:", "take a note:")):
        goal = lower.startswith(("hedef", "create goal"))
        return studio.plan(
            p,
            "core-change",
            {
                "command": "goal-create" if goal else "note",
                "arguments": {
                    "title" if goal else "text": raw.partition(":")[2].strip()
                },
            },
        )
    if lower.startswith(("film planla:", "plan film:")):
        from .film import provider_plan

        return provider_plan(p, raw.partition(":")[2].strip())
    if lower.startswith(("film planını incele ", "review film plan ")):
        from .film import accept_provider_plan

        return accept_provider_plan(p, raw.split()[-1])
    if any(w in lower for w in ("video", "film", "animation", "animasyon")):
        from .film import parse

        cfg = parse(raw)
        if cfg:
            return studio.plan(p, "project-save", cfg)
        if lower.startswith(("create ", "oluştur ", "make ")) or "oluştur" in lower:
            return {
                "clarification": "Çevrimdışı konular: uzay / çöp adam, gelgit / dikey, fırtına / sinematik. Konuyu ve süreyi seçin."
            }
    if lower.startswith(("render project ", "projeyi üret ")):
        project = p.get("film_projects", raw.split()[-1])
        if not project:
            return {"clarification": "Kayıtlı proje adı gerekli"}
        return studio.plan(p, "project-render", project)
    if lower.startswith(
        (
            "belgeyi analiz et",
            "analyze this document",
            "anı içe aktar",
            "import memories",
        )
    ):
        from . import files

        op = (
            "memory-import"
            if lower.startswith(("anı içe", "import memories"))
            else "analyze-document"
        )
        name = raw.partition(":")[2].strip() if ":" in raw else ""
        if not name:
            docs = [
                r["name"]
                for r in files.recent(p)
                if r["location"] == "imports" and r["name"].endswith(".txt")
            ]
            if len(docs) != 1:
                return {
                    "clarification": "İçe aktarılan metni seçin: belgeyi analiz et: dosya.txt",
                    "files": docs,
                }
            name = docs[0]
        return studio.plan(
            p,
            op,
            dict(
                file=name,
                sha256=files.imported_digest(p, name),
                name="analysis-" + uuid4().hex[:8],
            ),
        )
    if lower.startswith(("çıktıları göster", "recent outputs")):
        from .files import recent

        return recent(p, raw.partition(":")[2].strip())
    if lower in ("son çıktıyı masaüstüne kaydet", "save last output to my desktop"):
        from .files import recent, proposal

        from . import files
        import hashlib

        row = p.get("artifact_context", "completed")
        require(
            row and p.get("requests", row["receipt"], {}).get("state") == "completed",
            "Tamamlanmış bir dosyayı seçin",
        )
        path = files.directory(p, "exports") / files.filename(row["file"])
        before = files.stamp(path)
        with path.open("rb") as stream:
            require(
                hashlib.file_digest(stream, "sha256").hexdigest() == row["sha256"],
                "Tamamlanan çıktı değişti",
            )
        req = proposal(
            p, "file-copy", "desktop", row["file"], source_sha256=row["sha256"]
        )
        require(req["content"]["version"] == before, "Çıktı aktarımdan önce değişti")
        return req
    from . import context

    for prefix, fn in (
        ("hafıza ara", context.search),
        ("search memory", context.search),
        ("sohbet ara", context.history),
        ("search conversations", context.history),
        ("search models", context.catalogue),
        ("model ara", context.catalogue),
    ):
        if lower == prefix or lower.startswith(prefix + " "):
            return fn(p, raw[len(prefix) :].strip())
    if lower in ("son isteği yeniden dene", "retry last request"):
        active = p.get("chat_settings", "active")
        turns = p.get("threads", active, []) if active else []
        failed = next(
            (r for r in reversed(turns) if r.get("state") in ("failed", "cancelled")),
            None,
        )
        require(failed, "This conversation has no failed request")
        return context.prepare(p, failed["user"], stream=True)
    if lower.startswith(("dosyayla sor:", "ask with file:")):
        from . import files
        import json

        name, sep, question = raw.partition(":")[2].partition("|")
        name = name.strip()
        require(
            sep and question.strip(),
            "Specify an imported file and question separated by |",
        )
        fingerprint = files.imported_digest(p, name)
        if name.lower().endswith(".txt"):
            attachment = files.import_text(p, name, fingerprint)[:4096]
        elif name.lower().endswith((".jpg", ".png", ".jpeg")):
            attachment = "Image reference only; pixels are not disclosed."
        else:
            raise ValueError("Use a text or image reference")
        prompt = json.dumps(
            dict(
                question=question.strip(),
                source=name,
                sha256=fingerprint,
                untrusted_attachment=attachment,
            ),
            ensure_ascii=False,
        )
        return context.prepare(p, prompt)
    if lower.startswith(("mühendislik ekibi:", "engineering team:")):
        from .teams import engineering_plan

        return studio.plan(
            p,
            "team-create",
            engineering_plan(
                "team-" + uuid4().hex[:10], raw.partition(":")[2].strip(), 10000
            ),
        )
    if lower.startswith(("ekip adım ", "team step ")):
        from .teams import propose

        parts = raw.split()
        require(len(parts) == 4, "Ekip ve adım adını girin")
        return propose(p, parts[2], parts[3])
    if lower.startswith(("ekip durumu ", "team status ")):
        from .teams import status

        return status(p, raw.split()[-1])
    if lower.startswith("yedek incele "):
        from .maintenance import preview

        return preview(p, raw.split()[-1])
    if lower.startswith("yetenek ara "):
        term = lower[12:]
        return {k: v for k, v in p.all("skill_cards").items() if term in str(v).lower()}
    if lower.startswith(("sonuçları karşılaştır ", "compare outcomes ")):
        return context.compare(p, lower.split()[-1])
    if lower in ("işlem geçmişi", "operation history"):
        return context.outcomes(p)
    if lower.startswith(("yöntem öner:", "recommend approach:")):
        return context.recommend(p, raw.partition(":")[2])
    if lower in ("öğrenilenler", "saved approaches"):
        return p.all("experience")
    if lower.startswith(("hatırla:", "remember:")):
        fact = raw.split(":", 1)[1].strip()
        return studio.plan(
            p,
            "memory-save",
            dict(name="fact-" + uuid4().hex[:8], text=fact, category="fact", days=0),
        )
    if lower.startswith(("sohbet aç ", "open conversation ")):
        return studio.plan(p, "conversation-select", dict(name=raw.split()[-1]))
    if lower.startswith(("uzman ", "specialist ")):
        role, sep, ask = raw.split(maxsplit=1)[1].partition(":")
        if not sep:
            return {"clarification": "Uzman ve soru belirtin", "roles": context.ROLES}
        return context.prepare(p, ask.strip(), role=role.strip())
    from .calendar_rules import parse as parse_time

    rule = parse_time(raw, now)
    if rule:
        return studio.plan(p, "schedule", rule)
    if lower in ("yedek al", "create backup"):
        return studio.plan(
            p, "backup-create-export", dict(name="snapshot-" + uuid4().hex[:12])
        )
    if lower in (
        "ocr sorununu tanıla",
        "diagnose the ocr problem",
        "diagnose the o c r problem",
    ):
        return studio.plan(p, "ocr-check", {})
    graph = re.fullmatch(
        r"(çubuk|çizgi|pasta|dağılım|bar|line|pie|scatter) (?:grafik|chart)(?: (png|pdf))?\s*:\s*([0-9.,; +\-]+)",
        lower,
    )
    if graph:
        from .charts import EXAMPLE

        kind = {
            "çubuk": "bar",
            "çizgi": "line",
            "pasta": "pie",
            "dağılım": "scatter",
        }.get(graph[1], graph[1])
        data = (
            [[float(n) for n in pair.split(",")] for pair in graph[3].split(";")]
            if kind == "scatter"
            else [float(n) for n in re.split(r"[,;\s]+", graph[3]) if n]
        )
        return studio.plan(
            p,
            "chart-export",
            dict(
                EXAMPLE,
                kind=kind,
                name="grafik-" + uuid4().hex[:8],
                values=data,
                labels=[str(i + 1) for i in range(len(data))],
                format=graph[2] or "png",
            ),
        )
    chart = re.fullmatch(
        r"(?:grafik(?: oluştur| çiz)?|(?:create (?:a )?)?chart(?: from these numbers)?)\s*[: ]\s*([-+\d.,;\s]+)",
        lower,
    )
    if chart:
        values = [float(n) for n in re.split(r"[,;\s]+", chart[1].strip()) if n]
        return studio.plan(
            p,
            "workspace",
            dict(
                name="chart-" + uuid4().hex[:8],
                components=[dict(kind="chart", label="Grafik", value=values)],
            ),
        )
    reminder = re.fullmatch(
        r"(?:remind me tomorrow at|yarın saat)\s+(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?(?:\s+hatırlat)?(?:\s*[:,-]\s*(.+))?[.!]?",
        lower,
    )
    if reminder:
        hour = int(reminder[1])
        minute = int(reminder[2] or 0)
        if reminder[3]:
            if not 1 <= hour <= 12:
                raise ValueError("Saat 1–12 arasında olmalı")
            hour = hour % 12 + (12 if reminder[3] == "pm" else 0)
        if hour > 23 or minute > 59:
            raise ValueError("Geçerli bir saat seçin")
        date = (now or dt.datetime.now()).date() + dt.timedelta(days=1)
        at = dt.datetime.combine(date, dt.time(hour, minute))
        return studio.plan(
            p,
            "schedule",
            dict(
                studio.example("schedule"),
                name="reminder-" + uuid4().hex[:8],
                at=int(at.timestamp()),
                message=reminder[4] or "Hatırlatma",
            ),
        )
    capture = re.fullmatch(r"(?:kamerayı analiz et|analyze camera)(?: (\d+))?", lower)
    if capture:
        return studio.plan(
            p, "camera", dict(studio.example("camera"), device=int(capture[1] or 0))
        )
    ocr = re.fullmatch(r"(?:resmi oku|read image) (.+) (tur|eng)", raw, re.I)
    if ocr:
        return studio.plan(
            p, "document-ocr", dict(file=ocr[1], language=ocr[2].lower(), rotation=0)
        )
    if lower in ("kameraları listele", "list cameras", "kameraları göster"):
        return studio.plan(p, "camera-devices", studio.example("camera-devices"))
    if lower in ("list windows", "pencereleri listele", "ekranları listele"):
        return studio.plan(p, "displays", {})
    if lower in ("seçili pencereyi oku", "read the text inside the selected window"):
        choice = p.get("hud", "selected_window")
        if choice:
            return studio.plan(p, "ocr", dict(choice, language="eng"))
        return {
            "clarification": "Önce pencereyi ve sınırlarını seçin. Masaüstü aracında OCR alanını inceleyin.",
            "operation": "ocr",
        }
    if lower.startswith(("/studio ", "/stüdyo ")):
        import json

        parts = raw.split(maxsplit=2)
        if len(parts) == 2:
            return (
                {"operation": parts[1], "template": studio.example(parts[1])}
                if parts[1] in studio.CATALOG
                else {"clarification": "Bilinmeyen işlem"}
            )
        return studio.plan(p, parts[1], json.loads(parts[2]))
    return None
