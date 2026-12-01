"""Human-readable local results, with structured technical data left available."""

from pathlib import Path

WORDS = {
    "completed": "Tamamlandı",
    "pending": "Onay bekliyor",
    "failed": "Başarısız",
    "cancelled": "Durduruldu",
    "denied": "Reddedildi",
    "result": "Sonuç",
    "file": "Dosya",
    "name": "Ad",
    "bytes": "Bayt",
    "permissions": "Gerekli izinler",
    "destination": "Hedef",
    "workspace": "Çalışma alanı",
    "schedule": "Hatırlatıcı",
    "status": "Durum",
    "project": "Proje",
    "error": "Sorun",
    "state": "Durum",
    "saved": "Kaydedildi",
    "verified": "Doğrulandı",
    "in_progress": "Çalışıyor",
    "verified_free": "Ücretsizliği doğrulandı",
    "unknown": "Bilinmiyor",
    "strict": "Sıkı harcama koruması",
    "token_limit": "Token sınırı",
    "automatic_paid_fallback": "Ücretli yedek rota",
    "reported": "Maliyeti bildirilen",
    "reported_usd": "Bildirilen toplam (USD)",
    "attempts": "Deneme",
    "cause": "Neden",
    "component": "Bileşen",
    "confidence": "Kesinlik",
    "evidence": "Kanıt",
    "repair": "Önerilen onarım",
    "Derived index differs from registered operations": "Yetenek dizini kayıtlı işlemlerden farklı",
    "true": "Evet",
    "false": "Hayır",
}


def explain(raw):
    rules = [
        (
            ("billing", "ücretsiz", "zero-cost", "eligible", "paid"),
            "Ücretsiz kullanım doğrulanamadı. AI Merkezi’nde proje, hesap ve kota kanıtını yenileyin.",
        ),
        (
            ("401", "credential", "oauth", "api key"),
            "Hesap yetkisi eksik veya süresi dolmuş. Sağlayıcı hesabını ve kasa kaydını kontrol edin.",
        ),
        (
            ("403", "permission", "denied"),
            "İzin verilmedi. İstenen işlemin ve hesabın yetkisini kontrol edin.",
        ),
        (
            ("offline", "connection", "timeout", "unavailable"),
            "Bağlantı kurulamadı. Çevrimdışı ayarı, servis ve bağlantı durumunu kontrol edin.",
        ),
        (
            ("quota", "429", "budget", "token limit"),
            "Kota veya istek bütçesi yetersiz. Mevcut sınırları kontrol edin.",
        ),
        (
            ("model", "catalog"),
            "Seçilen model kullanılamıyor. Model kataloğunu ve rota ayarını kontrol edin.",
        ),
        (
            ("invalid", "unknown", "required", "unsupported"),
            "Girdi veya yapılandırma geçersiz. Alanları ve teknik ayrıntıları kontrol edin.",
        ),
    ]
    for words, message in rules:
        if any(w in raw.casefold() for w in words):
            return message
    if raw.isascii():
        return "İşlem başarısız. Teknik neden: " + raw[:360]
    return raw[:600]


def describe(value, depth=0):
    if isinstance(value, str):
        return WORDS.get(value, value)
    if value is None:
        return "Bilinmiyor"
    if isinstance(value, bool):
        return "Evet" if value else "Hayır"
    if isinstance(value, (int, float)):
        return str(value)
    if depth >= 4:
        return "Ayrıntılar panelinde"
    if isinstance(value, list):
        return "\n".join("• " + describe(el, depth + 1) for el in value[:24])
    if isinstance(value, dict):
        if (
            isinstance(value.get("state"), str)
            and value["state"] in WORDS
            and "request_id" in value
        ):
            value = {
                k: value[k]
                for k in ("state", "destination", "result", "error", "id")
                if k in value
            }
        return "\n".join(
            f"{WORDS.get(k, k)} · {describe(v, depth + 1)}"
            for k, v in list(value.items())[:40]
        )
    return str(value)


def preview(app, req):
    from .studio_hud import show_workspace
    from .files import directory, filename, stamp
    from .reactor.services import protected

    if req.get("destination") == "gemini-live" and req.get("state") in (
        "cancelled",
        "failed",
    ):
        from tkinter import ttk
        from .live_session import proposal

        parent = app.operator.window
        if parent is not None and parent.winfo_exists():
            old = parent.children.get("retrylive")
            if old:
                old.destroy()
            args = req["content"]

            def again():
                try:
                    with app.profile.transaction():
                        pending = proposal(
                            app.profile,
                            args["route"],
                            args["seconds"],
                            args["voice"],
                            "conversation" in args,
                        )
                    app.operator.track(pending)
                    app.operator.inspect(pending["id"])
                    button.destroy()
                except (ValueError, OSError) as exc:
                    app.operator.error(exc)

            button = ttk.Button(
                parent,
                name="retrylive",
                text="Yeni ses oturumunu incele",
                command=again,
            )
            button.pack()
        return
    result = req.get("result")
    if (
        req.get("state") != "completed"
        or req.get("operation") != "studio"
        or not isinstance(result, dict)
        or protected(app.profile, result)
    ):
        return
    if "file" in result and "sha256" in result:
        artifact_card(app, req)
    if req["destination"] == "workspace":
        if (
            app.profile.get("workspace_revision", result["workspace"])
            == req["request_id"]
        ):
            show_workspace(app, app.profile.get("workspaces", result["workspace"]))
    elif req["destination"] == "chart-export" and result.get("file", "").endswith(
        ".png"
    ):
        show_workspace(
            app,
            dict(
                name="grafik",
                components=[
                    dict(
                        kind="preview",
                        label=req["content"]["title"],
                        value=result["file"],
                    )
                ],
            ),
        )
    elif req["destination"] == "analyze-document" and result.get("file", "").endswith(
        ".txt"
    ):
        path = directory(app.profile, "exports") / filename(result["file"])
        if stamp(path)[2] < 16000:
            app.operator.show(path.read_text(encoding="utf8")[:4000])


def center(app, body):
    from tkinter import ttk
    import tkinter as tk
    from . import evolution
    from .studio_hud import review

    p = app.profile
    data = evolution.report(p)
    health = data["health"]
    cfg = data["autonomy"]
    label = ttk.Label(
        body,
        text=f"Özerklik düzeyi {cfg['level']}    ·    İzleme: {'etkin' if cfg['level'] else 'kapalı'}",
    )
    label.pack(anchor="w")
    from datetime import datetime

    style = ttk.Style(body)
    style.configure(
        "Evolution.Treeview",
        background="#092735",
        fieldbackground="#092735",
        foreground="#d0edf5",
    )
    tree = ttk.Treeview(
        body,
        style="Evolution.Treeview",
        columns=("state",),
        show="tree headings",
        height=8,
    )
    tree.tag_configure("observation", background="#092735", foreground="#d0edf5")
    details = {}

    def inspect_row(_):
        selected = tree.selection()
        if selected:
            app.operator.show(details[selected[0]])

    tree.bind("<Double-1>", inspect_row)
    tree.bind("<Return>", inspect_row)
    tree.heading("#0", text="Bileşen")
    tree.heading("state", text="Son gözlem")
    tree.pack(fill="both", expand=True)
    for key, v in (
        (
            "Son sağlık kontrolü",
            datetime.fromtimestamp(health["time"]).strftime("%d.%m.%Y %H:%M:%S")
            if health.get("time")
            else None,
        ),
        (
            "Boş RAM (MiB)",
            round(health.get("ram_available", 0) / 2**20) if health else None,
        ),
        (
            "Kullanılan RAM (MiB)",
            round(health.get("rss", 0) / 2**20) if health else None,
        ),
        ("Görevler", health.get("tasks")),
        ("Sağlayıcılar", health.get("routes")),
        ("Tanılar", health.get("diagnoses", [])),
        ("Kaydedilen hatalar", len(data["faults"])),
        ("İşçiler", data.get("workers", {})),
        ("Onarımlar", data["knowledge"]),
        ("Kota ve bildirilen maliyet", data["budgets"]),
        ("Kayıtlı sonuçlar", data["cumulative_outcomes"]),
        ("Geliştirme görevleri", data["engineering"]),
        ("Öğrenilen yöntemler", data["methods"]),
    ):
        value = describe(v).replace("\n", " · ").strip() or "Kayıt yok"
        node = tree.insert(
            "", "end", text=key, values=(value[:260],), tags=("observation",)
        )
        details[node] = {key: v}
    row = ttk.Frame(body)
    row.pack(fill="x")
    for title, op in [
        ("Sağlığı denetle", "evolution-health"),
        ("Dizini onar", "evolution-repair"),
        ("Geri al", "evolution-undo"),
        ("OCR tanısı", "ocr-check"),
    ]:
        ttk.Button(row, text=title, command=lambda key=op: review(app, key, {})).pack(
            side="left"
        )
    level = tk.IntVar(body, value=cfg["level"])
    automatic = tk.BooleanVar(body, value=cfg["repair_catalog"])
    opts = ttk.Frame(body)
    opts.pack(fill="x")
    ttk.Combobox(
        opts, values=list(range(5)), width=3, state="readonly", textvariable=level
    ).pack(side="left")
    ttk.Checkbutton(
        opts,
        text="Yalnızca türetilmiş yetenek dizinini otomatik onar",
        variable=automatic,
    ).pack(side="left")
    ttk.Button(
        opts,
        text="Yetkiyi incele",
        command=lambda: review(
            app,
            "evolution-config",
            dict(level=level.get(), repair_catalog=automatic.get()),
        ),
    ).pack(side="left")


def artifact_card(app, req):
    from tkinter import ttk, filedialog
    from PIL import ImageTk
    from . import files, dialogs

    result = req["result"]
    src = files.directory(app.profile, "exports") / files.filename(result["file"])
    parent = app.operator.window
    if parent is None or not parent.winfo_exists():
        return
    old = parent.children.get("artifact")
    if old:
        old.destroy()
    box = ttk.Frame(parent, name="artifact")
    box.pack(fill="x")
    ttk.Label(
        box,
        text=f"{src.name} · {src.suffix[1:].upper()} · {result.get('bytes', src.stat().st_size):,} B\n{src}",
        wraplength=650,
    ).pack(side="left")
    if req["destination"] == "project-render":
        from .film import preview, load_overlay

        im = preview(req["content"], 0, load_overlay(app.profile, req["content"]))
        im.thumbnail((144, 90))
        pic = ttk.Label(box)
        pic.image = ImageTk.PhotoImage(im, master=pic)
        pic.configure(image=pic.image)
        pic.pack(side="left")

    def save():
        target = filedialog.asksaveasfilename(parent=parent, initialfile=src.name)
        if not target:
            return
        path = Path(target)
        try:
            replace = path.exists()
            if replace and not dialogs.askyesno(
                "Üzerine yaz", str(path), parent=parent
            ):
                return
            with app.profile.transaction():
                location = files.pick_directory(app.profile, path.parent)
                proposal = files.proposal(
                    app.profile,
                    "file-copy",
                    location,
                    src.name,
                    path.name,
                    replace,
                    source_sha256=result["sha256"],
                )
            app.operator.track(proposal)
            app.operator.inspect(proposal["id"])
        except (ValueError, OSError) as exc:
            app.operator.error(exc)

    ttk.Button(box, text="Farklı kaydet…", command=save).pack(side="right")
