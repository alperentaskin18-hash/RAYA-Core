"""Embedded capability forms on the existing workflow canvas."""

import json
import tkinter as tk
from tkinter import ttk, filedialog
from pathlib import Path
from . import studio
from .studio_hud import review, advanced_studio, show_workspace

LABELS = {
    "workspace": "Çalışma alanı",
    "displays": "Pencereler",
    "screen": "Ekran görüntüsü",
    "input": "Masaüstü girdisi",
    "ocr": "Ekrandan oku",
    "camera-devices": "Kamera seçimi",
    "camera": "Kamera analizi",
    "gesture": "El hareketleri",
    "agents": "Uzmanlar",
    "schedule": "Hatırlatıcı",
    "flow-create": "İş akışı",
    "stickman": "Karakter filmi",
    "shorts": "Kısa film",
    "cinema": "Sinematik film",
    "file-copy": "Dosyayı aktar",
    "file-import": "Dosya ekle",
}
LABELS.update(
    {
        "dashboard": "Stüdyo ana sayfası",
        "evolution-health": "Evrim merkezi",
        "evolution-config": "Özerklik ayarları",
        "evolution-repair": "Yetenek dizinini onar",
        "evolution-undo": "Onarımı geri al",
        "evolution-skill": "Yöntemi etkinleştir",
        "evolution-use": "Öğrenilen yöntemi kullan",
        "evolution-delete": "Yöntemi kaldır",
        "engineering-impact": "Kaynak etki analizi",
        "engineering-repair": "İzole kaynak onarımı",
        "update-stage": "Sürüm önizlemesi",
        "update-rollback": "Önizlemeyi geri al",
        "evolution-capabilities": "Yetenek durumu",
        "worker-recover": "İşçiyi kurtar",
        "gemini-live-catalog": "Canlı ses modelleri",
        "omni-account-check": "OmniRoute kota denetimi",
        "official-doc": "Resmî belgeyi getir",
        "correction-save": "Düzeltmeyi kaydet",
        "correction-undo": "Düzeltmeyi geri al",
        "correction-delete": "Düzeltmeyi kaldır",
        "chart-export": "Grafiği dışa aktar",
        "backup-create-export": "Yedek oluştur ve dışa aktar",
        "ocr-check": "OCR tanısı",
        "gemini-live": "Gemini canlı ses",
        "core-change": "Çekirdek işlemi",
        "desktop-sequence": "Masaüstü adımları",
        "diagnostics": "Sistem tanısı",
        "flow-recover": "İş akışını kurtar",
        "install-ffmpeg": "FFmpeg kurulumu",
        "notification-options": "Bildirim tercihleri",
        "result-export": "Sonucu dışa aktar",
        "asset-register": "Varlık kaydı",
        "output-location": "Çıktı konumları",
        "backup-export": "Yedeği dışa aktar",
        "backup-import": "Yedeği içe aktar",
        "file-open": "Dosya aç",
        "project-save": "Film düzenleyici",
        "project-render": "Film üretimi",
        "memory-export": "Hafızayı dışa aktar",
        "memory-import": "Hafızayı içe aktar",
        "analyze-document": "Belge incelemesi",
        "conversation-export": "Konuşmayı dışa aktar",
        "team-create": "Uzman ekibi oluştur",
        "dependency-check": "Kurulum denetimi",
        "install-ocr-tur": "Türkçe OCR kurulumu",
        "backup": "Profil yedeği",
        "restore": "Yeni profile kurtar",
        "notification-state": "Bildirim durumu",
        "quiet-hours": "Sessiz saatler",
        "resource-mode": "Kaynak kullanımı",
        "skill-rollback": "Yetenek sürümünü geri al",
        "skill-card": "Yetenek kartı",
        "document-ocr": "Belgeden metin oku",
        "memory-save": "Hafızaya kaydet",
        "memory-delete": "Hafızadan sil",
        "conversation-select": "Konuşma seç",
        "experience-save": "Yöntemi kaydet",
        "experience-delete": "Yöntemi kaldır",
        "schedule-remove": "Hatırlatıcıyı kaldır",
        "flow-rollback": "İş akışını geri al",
    }
)
FIELDS = {
    "name": "Ad",
    "seconds": "Süre (s)",
    "fps": "Kare/sn",
    "format": "Biçim",
    "device": "Aygıt numarası",
    "message": "Bildirim metni",
    "text": "Metin",
    "budget": "Karakter bütçesi",
    "at": "Başlangıç (Unix)",
    "scene": "Sahne",
    "title": "Başlık",
    "caption": "Altyazı",
    "components": "Bileşenler",
    "analysis": "Analizler",
    "kind": "Tür",
    "interval": "Tekrar (s)",
    "threshold": "Eşik",
    "monitor": "Monitör",
    "steps": "Adımlar",
    "scope": "İzinler",
}


def transfer(app, importing):
    from . import files

    folders = {Path.home() / dirname: key for key, dirname in files.LOCATIONS.items()}
    if importing:
        selected = filedialog.askopenfilename(parent=app.root)
        if not selected:
            return
        path = Path(selected)
        where = folders.get(path.parent)
        name = target = path.name
    else:
        selected = filedialog.askopenfilename(
            parent=app.root, initialdir=files.directory(app.profile, "exports")
        )
        if not selected:
            return
        path = Path(selected)
        if path.parent != files.directory(app.profile, "exports"):
            return app.toast("Profil çıktısı seçin")
        dest = filedialog.asksaveasfilename(parent=app.root, initialfile=path.name)
        if not dest:
            return
        where = folders.get(Path(dest).parent)
        name = path.name
        target = Path(dest).name
    try:
        if where is None:
            with app.profile.transaction():
                where = files.pick_directory(
                    app.profile, path.parent if importing else Path(dest).parent
                )
        from . import dialogs

        replace = False
        if not importing and (files.directory(app.profile, where) / target).exists():
            replace = dialogs.askyesno(
                "Mevcut dosyanın üzerine yaz",
                f"{target} içeriğini değiştirmek için ayrı onay verilsin mi?",
                parent=app.root,
            )
            if not replace:
                return
        app.operator.control(
            "studio-transfer",
            dict(
                operation="file-import" if importing else "file-copy",
                location=where,
                source=name,
                name=target,
                replace=replace,
            ),
            lambda req: app.operator.inspect(req["id"])
            if req.get("id")
            else app.operator.show(req),
        )
    except (ValueError, OSError) as e:
        app.operator.error(e)


def open_panel(app, initial):
    app.navigate("İş Akışı")
    old = app.canvas.children.get("workspace")
    if old:
        old.destroy()
    panel = ttk.Frame(app.canvas, name="workspace", padding=8)
    app.place_workspace()
    nav = ttk.Frame(panel)
    nav.pack(side="left", fill="y", padx=(0, 10))
    from .skill_panel import open_lab
    ttk.Button(nav, text="Yetenek atölyesi · 12", command=lambda: open_lab(app, panel)).pack(fill="x")
    listing = tk.Listbox(nav, exportselection=False, width=25, height=12)
    listing.pack(fill="both", expand=True)
    choices = [
        "dashboard",
        "project-save",
        *[op for op in studio.CATALOG if op != "project-save"],
    ]
    for op in choices:
        listing.insert("end", LABELS.get(op, op))
    body = ttk.Frame(panel)
    body.pack(fill="both", expand=True)

    def draw(op):
        for widget in body.winfo_children():
            widget.destroy()
        ttk.Label(body, text=LABELS.get(op, op), font=("Segoe UI", 14, "bold")).pack(
            anchor="w"
        )
        if op == "dashboard":
            grid = ttk.Frame(body)
            grid.pack(fill="both", expand=True)
            cards = (
                ("Evrim merkezi", "evolution-health"),
                ("Yedek al ve dışa aktar", "backup-create-export"),
                ("Ekran ve OCR", "ocr"),
                ("Kamera analizi", "camera"),
                ("El hareketleri", "gesture"),
                ("Film düzenleyici", "project-save"),
                ("Uzman ekibi", "team-create"),
                ("İş akışı", "flow-create"),
                ("Çalışma alanı", "workspace"),
                ("Hatırlatıcılar", "schedule"),
                ("Kurulum denetimi", "dependency-check"),
            )
            for i, (label, target) in enumerate(cards):

                def choose(key=target):
                    listing.selection_clear(0, "end")
                    listing.selection_set(choices.index(key))
                    listing.see(choices.index(key))
                    draw(key)

                ttk.Button(grid, text=label, command=choose).grid(
                    row=i // 3, column=i % 3, sticky="nsew", padx=4, pady=4
                )
            for i in range(3):
                grid.columnconfigure(i, weight=1)
                grid.rowconfigure(i, weight=1)
            return
        ttk.Label(body, text="İzinler · " + ", ".join(studio.CATALOG[op][1])).pack(
            anchor="w"
        )
        if op == "evolution-health":
            from .presentation import center

            center(app, body)
            return
        if op == "backup-create-export":
            from uuid import uuid4

            ttk.Label(
                body,
                text="Çalışma alanları, filmler, hafıza ve seçili tercihler. Kasa, sağlayıcı anahtarları ve medya hariç.",
            ).pack(anchor="w")
            ttk.Label(
                body, text="Hedef: " + str(app.profile.directory / "exports")
            ).pack(anchor="w")
            ttk.Button(
                body,
                text="Yeni yedeği oluştur ve dışa aktar",
                command=lambda: review(
                    app, op, dict(name="snapshot-" + uuid4().hex[:12])
                ),
            ).pack(anchor="w")
            from time import time

            def schedule_backup():
                review(
                    app,
                    "schedule",
                    dict(
                        studio.example("schedule"),
                        kind="backup-review",
                        name="backup-review",
                        at=int(time()) + 86400,
                        interval=86400,
                        message="Yedekleme incelemesi",
                    ),
                )

            ttk.Button(
                body,
                text="Her gün yedekleme onayı iste (HUD açıkken)",
                command=schedule_backup,
            ).pack(anchor="w")
            ttk.Button(
                body,
                text="Yedekleme zamanlamasını kaldır",
                command=lambda: review(
                    app, "schedule-remove", dict(name="backup-review")
                ),
            ).pack(anchor="w")
            return
        if op == "schedule":
            from datetime import date, datetime, timedelta

            phrase = tk.StringVar(body, value="1 dakika sonra hatırlat: Hatırlatma")
            ttk.Label(body, text="Ne zaman ve ne hatırlatayım?").pack(anchor="w")
            ttk.Entry(body, textvariable=phrase).pack(fill="x")
            ttk.Button(
                body,
                text="İsteği incele",
                command=lambda: app.operator.submit(phrase.get()),
            ).pack(anchor="w")
            row = ttk.Frame(body)
            row.pack(fill="x")
            day = tk.StringVar(row, value=str(date.today() + timedelta(days=1)))
            clock = tk.StringVar(row, value="09:00")
            msg = tk.StringVar(row, value="Hatırlatma")
            for label, var in (
                ("Tarih (YYYY-MM-DD)", day),
                ("Saat", clock),
                ("Bildirim", msg),
            ):
                ttk.Label(row, text=label).pack(side="left")
                ttk.Entry(row, textvariable=var, width=14).pack(side="left")

            def schedule_date():
                from uuid import uuid4

                try:
                    at = datetime.fromisoformat(day.get() + "T" + clock.get())
                    if at <= datetime.now():
                        raise ValueError("Gelecek bir saat seçin")
                    review(
                        app,
                        "schedule",
                        dict(
                            studio.example("schedule"),
                            name="reminder-" + uuid4().hex[:8],
                            at=int(at.timestamp()),
                            message=msg.get(),
                        ),
                    )
                except ValueError as exc:
                    app.operator.error(exc)

            ttk.Button(
                body, text="Seçili tarihte hatırlat", command=schedule_date
            ).pack(anchor="w")
            return
        if op == "workspace":
            workspace_builder(app, body)
            return
        if op in ("project-save", "project-render"):
            from . import editing, film

            source = ttk.Frame(body)
            source.pack(fill="x")
            stored = app.profile.all("film_projects")
            names = {
                "Uzay · çöp adam": "space",
                "Gelgit · kısa film": "tides",
                "Fırtına · sinema": "storm",
            }
            drafts = app.profile.all("film_drafts")
            draft_names = {"Taslak · " + k: v for k, v in drafts.items()}
            pick = ttk.Combobox(
                source, values=[*names, *stored, *draft_names], state="readonly"
            )
            pick.current(0)
            pick.pack(side="left")
            main = ttk.Frame(body)
            main.pack(fill="both", expand=True)

            def load(*_):
                for child in main.winfo_children():
                    child.destroy()
                key = pick.get()
                editing.timeline(
                    app,
                    main,
                    film.template(names[key])
                    if key in names
                    else draft_names[key]
                    if key in draft_names
                    else stored[key],
                )

            pick.bind("<<ComboboxSelected>>", load)
            load()
            return
        if op in ("file-import", "file-copy"):
            ttk.Button(
                body,
                text="Dosya seç ve incele",
                command=lambda: transfer(app, op == "file-import"),
            ).pack()
            return
        if op == "team-create":
            team_view(app, body)
        defaults = studio.example(op)
        inputs = {}
        actions = ttk.Frame(body)
        actions.pack(side="bottom", fill="x")
        canvas = tk.Canvas(body, highlightthickness=0)
        bar = ttk.Scrollbar(body, command=canvas.yview)
        bar.pack(side="right", fill="y")
        canvas.pack(fill="both", expand=True)
        canvas.configure(yscrollcommand=bar.set)
        form = ttk.Frame(canvas)
        slot = canvas.create_window(0, 0, anchor="nw", window=form)
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(slot, width=e.width))
        form.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        for k, v in defaults.items():
            line = ttk.Frame(form)
            line.pack(fill="x", pady=2)
            ttk.Label(line, text=FIELDS.get(k, k), width=18).pack(side="left")
            if isinstance(v, bool):
                var = tk.BooleanVar(line, value=v)
                widget = ttk.Checkbutton(line, variable=var)
            else:
                var = tk.StringVar(
                    line,
                    value=v
                    if isinstance(v, str)
                    else json.dumps(v, ensure_ascii=False),
                )
                widget = ttk.Entry(line, textvariable=var)
            widget.pack(fill="x", expand=True)
            inputs[k] = var
        selection = (
            desktop_picker(app, form, inputs, op)
            if op in ("ocr", "screen")
            else lambda: {}
        )

        def arguments():
            return {
                **selection(),
                **{
                    k: (
                        inputs[k].get()
                        if isinstance(v, (bool, str))
                        else json.loads(inputs[k].get())
                    )
                    for k, v in defaults.items()
                },
            }

        def submit():
            try:
                args = arguments()
                if op == "gemini-live":
                    from .live_session import binding

                    args["binding"] = binding(app.profile, args["route"])
                review(app, op, args)
            except ValueError as e:
                app.operator.error(e)

        ttk.Button(actions, text="İncele", command=submit).pack(side="left")
        if op == "workspace":

            def saved():
                rows = app.profile.all("workspaces")
                app.operator.choose(
                    "Çalışma alanları",
                    [(k, k) for k in rows],
                    lambda k: show_workspace(app, rows[k]),
                )

            ttk.Button(actions, text="Kayıtlı alanlar", command=saved).pack(side="left")
        ttk.Button(actions, text="İptal", command=app.operator.cancel_active).pack(
            side="right"
        )

    listing.bind(
        "<<ListboxSelect>>",
        lambda e: draw(choices[listing.curselection()[0]])
        if listing.curselection()
        else None,
    )
    ttk.Button(nav, text="Dosyalar", command=lambda: output_center(app)).pack(fill="x")
    ttk.Button(nav, text="Konuşmalar", command=lambda: conversation(app)).pack(fill="x")
    ttk.Button(
        nav, text="Geçmiş", command=lambda: app.operator.show(app.data["requests"])
    ).pack(fill="x")
    ttk.Button(nav, text="Gelişmiş JSON", command=lambda: advanced_studio(app)).pack(
        fill="x"
    )
    ttk.Button(nav, text="Kapat", command=panel.destroy).pack(fill="x")
    listing.selection_set(choices.index(initial))
    listing.see(choices.index(initial))
    draw(initial)


def notification_center(app):
    from .reactor.services import visible

    w = app.root.children.get("notifications")
    if w:
        w.lift()
        return
    w = tk.Toplevel(app.root, name="notifications")
    w.title("Bildirim merkezi")
    group = tk.StringVar(w, value="tümü")
    filt = ttk.Combobox(
        w,
        textvariable=group,
        values=("tümü", "okunmamış", "reminder", "deadline", "ram", "task-verified"),
        state="readonly",
    )
    filt.pack(fill="x")
    box = tk.Listbox(w, width=72, height=14)
    box.pack(fill="both", expand=True)
    keys = []

    def refresh(*_):
        keys.clear()
        box.delete(0, "end")
        rows = app.profile.all("notifications")
        for key, item in sorted(rows.items(), key=lambda pair: -pair[1]["time"]):
            cat = item.get("category", "reminder")
            if (
                group.get() == "okunmamış"
                and item.get("read")
                or group.get() not in ("tümü", "okunmamış", cat)
            ):
                continue
            keys.append(key)
            box.insert(
                "end",
                ("   " if item.get("read") else "• ")
                + cat
                + "   "
                + str(visible(app.profile, item["message"])),
            )
        w.title(
            "Bildirim merkezi · "
            + str(sum(not r.get("read") for r in rows.values()))
            + " okunmamış"
        )

    def mark():
        if box.curselection():
            key = keys[box.curselection()[0]]
            review(
                app,
                "notification-state",
                dict(
                    name=key, read=not app.profile.get("notifications", key).get("read")
                ),
            )

    filt.bind("<<ComboboxSelected>>", refresh)
    refresh()
    ttk.Button(w, text="Okundu durumunu değiştir", command=mark).pack(side="left")
    ttk.Button(w, text="Yenile", command=refresh).pack(side="left")


def conversation(app):
    from . import context
    from .reactor.services import visible

    w = app.root.children.get("conversations")
    if w:
        w.lift()
        return
    w = tk.Toplevel(app.root, name="conversations")
    w.title("Konuşmalar")
    name = tk.StringVar(w, value=app.profile.get("chat_settings", "active", "general"))
    query = tk.StringVar(w)
    row = ttk.Frame(w)
    row.pack(fill="x")
    pick = ttk.Combobox(row, textvariable=name, values=list(app.profile.all("threads")))
    pick.pack(side="left")
    ttk.Button(
        row,
        text="Oturumu seç",
        command=lambda: review(app, "conversation-select", {"name": name.get()}),
    ).pack(side="left")
    ttk.Entry(row, textvariable=query).pack(side="left")
    transcript = tk.Text(w, width=80, height=18, wrap="word")
    transcript.pack(fill="both", expand=True)

    def refresh(*_):
        turns = context.history(app.profile, query.get()).get(name.get(), [])
        transcript.configure(state="normal")
        transcript.delete("1.0", "end")
        for t in turns:
            transcript.insert(
                "end",
                str(visible(app.profile, t["user"]))
                + "\n"
                + str(visible(app.profile, t["assistant"]))
                + "\n\n",
            )
        transcript.configure(state="disabled")

    ttk.Button(row, text="Ara / yenile", command=refresh).pack(side="left")
    pick.bind("<<ComboboxSelected>>", refresh)
    refresh()
    msg = ttk.Entry(w)
    msg.pack(fill="x")

    def submit():
        if name.get() != app.profile.get("chat_settings", "active"):
            return app.toast("Önce oturumu seçip onaylayın")
        app.operator.submit("/akış " + msg.get())

    ttk.Button(w, text="Gönderimi incele", command=submit).pack(side="left")
    ttk.Button(
        w,
        text="Yeniden dene",
        command=lambda: app.operator.submit("Son isteği yeniden dene"),
    ).pack(side="left")
    ttk.Button(
        w,
        text="Dışa aktar",
        command=lambda: review(
            app, "conversation-export", dict(name=name.get(), thread=name.get())
        ),
    ).pack(side="left")
    ttk.Button(w, text="Durdur", command=app.operator.cancel_active).pack(side="left")


def desktop_picker(app, body, inputs, op):
    """Select observed geometry without taking another screenshot."""
    from .computer import selected_region

    row = app.profile.db.execute(
        "SELECT value FROM objects WHERE kind='requests' AND json_extract(value,'$.destination')='displays' AND json_extract(value,'$.state')='completed' ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    ttk.Button(
        body, text="Pencere listesini al", command=lambda: review(app, "displays", {})
    ).pack(anchor="w")
    if not row:
        return lambda: {}
    from .reactor.services import protected

    inventory = json.loads(row[0])["result"]
    windows = [
        r for r in inventory["windows"] if not protected(app.profile, r["title"])
    ]
    title = tk.StringVar(body)
    combo = ttk.Combobox(
        body,
        textvariable=title,
        state="readonly",
        width=48,
        values=[f"{r['id']} · {r['title']}" for r in windows],
    )
    combo.pack(fill="x")
    hide = tk.BooleanVar(body)
    ttk.Checkbutton(
        body, text="Yakalama sırasında ana HUD’u gizle", variable=hide
    ).pack(anchor="w")
    selection = {}

    def select(event):
        try:
            geometry = selected_region(inventory, windows[combo.current()]["id"])
            inputs["monitor"].set(geometry["monitor"])
            inputs["box"].set(json.dumps(geometry["box"]))
            selection.update(geometry)
            with app.profile.transaction():
                app.profile.put("hud", "selected_window", geometry)
        except (IndexError, ValueError) as exc:
            app.operator.error(exc)

    combo.bind("<<ComboboxSelected>>", select)
    screens = inventory["monitors"]
    if screens:
        mapview = tk.Canvas(
            body, width=350, height=115, background="#071b28", highlightthickness=0
        )
        mapview.pack(fill="x")
        x0 = min(m["left"] for m in screens)
        y0 = min(m["top"] for m in screens)
        scale = min(
            340 / max(1, max(m["left"] + m["width"] for m in screens) - x0),
            105 / max(1, max(m["top"] + m["height"] for m in screens) - y0),
        )
        for i, m in enumerate(screens, 1):
            x = 5 + (m["left"] - x0) * scale
            y = 5 + (m["top"] - y0) * scale
            mapview.create_rectangle(
                x, y, x + m["width"] * scale, y + m["height"] * scale, outline="#49c5de"
            )
            mapview.create_text(x + 5, y + 5, text=str(i), fill="#ddf5ff", anchor="nw")
        start = []

        def press(ev):
            start[:] = [ev.x, ev.y]

        def drag(ev):
            if not start:
                return
            mapview.delete("region")
            mapview.create_rectangle(
                *start, ev.x, ev.y, outline="#ffba63", tags="region"
            )

        def release(ev):
            if not start:
                return
            x, y = sorted((start[0], ev.x))
            top, bottom = sorted((start[1], ev.y))
            start.clear()
            left = int((x - 5) / scale + x0)
            right = int((y - 5) / scale + x0)
            t = int((top - 5) / scale + y0)
            b = int((bottom - 5) / scale + y0)
            for i, m in enumerate(screens, 1):
                if (
                    m["left"] <= left < right <= m["left"] + m["width"]
                    and m["top"] <= t < b <= m["top"] + m["height"]
                ):
                    geom = dict(
                        monitor=i,
                        box=[left - m["left"], t - m["top"], right - left, b - t],
                    )
                    try:
                        studio.validate("screen", geom)
                    except ValueError as e:
                        app.operator.error(e)
                        return
                    selection.clear()
                    title.set("")
                    inputs["monitor"].set(i)
                    inputs["box"].set(json.dumps(geom["box"]))
                    return
            app.toast("Tek monitör içinde bir alan seçin")

        mapview.bind("<Button-1>", press)
        mapview.bind("<B1-Motion>", drag)
        mapview.bind("<ButtonRelease-1>", release)
    return lambda: dict(
        {"target": selection["target"]} if selection else {}, hide_hud=hide.get()
    )


def output_center(app):
    from . import files
    from .reactor.services import visible
    from PIL import Image, ImageTk

    w = app.root.children.get("outputs")
    if w:
        w.lift()
        return
    w = tk.Toplevel(app.root, name="outputs")
    w.title("Dosyalar ve çıktılar")
    query = tk.StringVar(w)
    ttk.Entry(w, textvariable=query).pack(fill="x")
    box = tk.Listbox(w, width=68, height=13, exportselection=False)
    box.pack(fill="both", expand=True)
    rows = []

    def refresh():
        rows[:] = files.recent(app.profile, query.get())
        box.delete(0, "end")
        for row in rows:
            box.insert(
                "end", f"{row['location']}  ·  {row['name']}  ·  {row['bytes']:,} B"
            )

    def selected():
        if not box.curselection():
            raise ValueError("Bir dosya seçin")
        return rows[box.curselection()[0]]

    def view():
        try:
            r = selected()
            path = files.directory(app.profile, r["location"]) / files.filename(
                r["name"]
            )
            files.stamp(path)
            if path.suffix.lower() in (".txt", ".csv"):
                with path.open("rb") as f:
                    text = f.read(65536).decode("utf-8", errors="replace")
                return app.operator.show(visible(app.profile, text))
            if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif"):
                with Image.open(path, formats=["PNG", "JPEG", "GIF"]) as im:
                    if im.width * im.height > 8_000_000:
                        raise ValueError("Görüntü çok büyük")
                    im.thumbnail((640, 420))
                    photo = ImageTk.PhotoImage(im, master=w)
                d = tk.Toplevel(w)
                d.title(path.name)
                label = ttk.Label(d, image=photo)
                label.image = photo
                label.pack()
            else:
                open_system(False)
        except (ValueError, OSError) as exc:
            app.operator.error(exc)

    def open_system(folder):
        try:
            r = selected()
            if not folder and not r["name"].lower().endswith((".mp4", ".wav")):
                raise ValueError("Yerel önizleme kullanın")
            review(
                app,
                "file-open",
                dict(
                    name=r["name"],
                    location=r["location"],
                    folder=folder,
                    version=files.stamp(
                        files.directory(app.profile, r["location"]) / r["name"]
                    ),
                ),
            )
        except (ValueError, OSError) as exc:
            app.operator.error(exc)

    buttons = ttk.Frame(w)
    buttons.pack(fill="x")
    for label, fn in (
        ("Ara", refresh),
        ("Aç", view),
        ("Klasörü aç", lambda: open_system(True)),
        ("Aktar", lambda: transfer(app, False)),
    ):
        ttk.Button(buttons, text=label, command=fn).pack(side="left")
    refresh()


def workspace_builder(app, body):
    spec = studio.example("workspace")
    name = tk.StringVar(body, value=spec["name"])
    components = list(spec["components"])
    top = ttk.Frame(body)
    top.pack(fill="x")
    ttk.Label(top, text="Çalışma alanı adı").pack(side="left")
    ttk.Entry(top, textvariable=name).pack(side="left", fill="x", expand=True)
    box = tk.Listbox(body, height=5, exportselection=False)
    box.pack(fill="both", expand=True)

    def refresh():
        box.delete(0, "end")
        for item in components:
            box.insert("end", item["label"] + "  ·  " + item["kind"])

    def open_saved():
        rows = app.profile.all("workspaces")

        def load(key):
            name.set(key)
            components[:] = rows[key]["components"]
            refresh()

        app.operator.choose("Kayıtlı çalışma alanları", [(k, k) for k in rows], load)

    ttk.Button(top, text="Aç", command=open_saved).pack(side="right")
    kind = tk.StringVar(body, value="chart")
    label = tk.StringVar(body, value="Ölçümler")
    value = tk.StringVar(body, value="4, 8, 3")
    form = ttk.Frame(body)
    form.pack(fill="x")
    ttk.Combobox(
        form,
        width=10,
        textvariable=kind,
        values=(
            "card",
            "panel",
            "chart",
            "table",
            "progress",
            "action",
            "form",
            "preview",
        ),
        state="readonly",
    ).pack(side="left")
    ttk.Entry(form, textvariable=label, width=15).pack(side="left")
    ttk.Entry(form, textvariable=value).pack(side="left", fill="x", expand=True)

    def get():
        return dict(name=name.get(), components=components.copy())

    def add():
        try:
            k = kind.get()
            v = value.get()
            if k == "chart":
                v = [float(x) for x in v.split(",")]
            if k == "table":
                v = [[c.strip() for c in row.split(",")] for row in v.split("|")]
            if k == "progress":
                v = float(v)
            item = dict(kind=k, label=label.get(), value=v)
            studio.validate_workspace(
                dict(name=name.get(), components=[*components, item])
            )
            components.append(item)
            refresh()
        except (ValueError, TypeError) as exc:
            app.operator.error(exc)

    def remove():
        if box.curselection():
            components.pop(box.curselection()[0])
            refresh()

    controls = ttk.Frame(body)
    controls.pack(fill="x")
    ttk.Button(controls, text="Bileşen ekle", command=add).pack(side="left")
    ttk.Button(controls, text="Seçileni kaldır", command=remove).pack(side="left")

    def display():
        try:
            show_workspace(app, get())
        except ValueError as exc:
            app.operator.error(exc)

    ttk.Button(controls, text="Önizle", command=display).pack(side="left")
    ttk.Button(
        controls, text="Kaydı incele", command=lambda: review(app, "workspace", get())
    ).pack(side="right")
    refresh()


def install_drop(app):
    """Register the native drop target only when the optional TkDND extension exists."""
    try:
        app.root.tk.call("package", "require", "tkdnd")
    except tk.TclError:
        return False

    def receive(data):
        try:
            from .files import LOCATIONS

            items = app.root.tk.splitlist(data)
            if len(items) != 1:
                raise ValueError("Her seferinde bir dosya seçin")
            path = Path(items[0])
            location = next(
                (
                    name
                    for name, folder in LOCATIONS.items()
                    if path.parent == Path.home() / folder
                ),
                None,
            )
            if location is None:
                raise ValueError(
                    "Masaüstü, Belgeler veya İndirilenler altında bir dosya seçin"
                )
            app.operator.control(
                "studio-transfer",
                dict(
                    operation="file-import",
                    source=path.name,
                    name=path.name,
                    location=location,
                ),
                lambda r: app.operator.inspect(r["id"])
                if r.get("id")
                else app.operator.show(r),
            )
            return "copy"
        except (ValueError, OSError) as exc:
            app.operator.error(exc)
            return "refuse_drop"

    canvas = app.canvas
    try:
        canvas.tk.call("tkdnd::drop_target", "register", canvas._w, ("DND_Files",))
        callback = canvas.register(receive)
        canvas.tk.call("bind", canvas._w, "<<Drop:DND_Files>>", callback + " %D")
    except tk.TclError:
        return False
    return True


def team_view(app, body):
    from . import teams
    from .reactor.services import visible

    names = list(app.profile.all("teams"))
    if not names:
        return
    row = ttk.Frame(body)
    row.pack(fill="x")
    choice = ttk.Combobox(row, values=names, state="readonly", width=18)
    choice.current(0)
    choice.pack(side="left")
    table = ttk.Treeview(
        body, columns=("role", "needs", "state"), show="tree headings", height=4
    )
    for col, title in (
        ("#0", "Adım"),
        ("role", "Uzman"),
        ("needs", "Bağımlılıklar"),
        ("state", "Durum"),
    ):
        table.heading(col, text=title)
        table.column(col, width=95)
    table.pack(fill="x")

    def refresh(*_):
        for item in table.get_children():
            table.delete(item)
        for key, node in teams.status(app.profile, choice.get()).items():
            table.insert(
                "",
                "end",
                iid=key,
                text=key,
                values=(node["role"], ", ".join(node["needs"]), node["state"]),
            )

    def request():
        if table.selection():
            app.operator.submit(
                "ekip adım " + choice.get() + " " + table.selection()[0]
            )

    def evidence():
        if table.selection():
            node = teams.status(app.profile, choice.get())[table.selection()[0]]
            if node["receipt"]:
                app.operator.show(
                    visible(
                        app.profile,
                        app.profile.get("requests", node["receipt"]).get(
                            "result", node
                        ),
                    )
                )

    choice.bind("<<ComboboxSelected>>", refresh)
    refresh()
    for text, fn in (
        ("Yenile", refresh),
        ("Adımı incele", request),
        ("Teslimatı göster", evidence),
    ):
        ttk.Button(row, text=text, command=fn).pack(side="left")
