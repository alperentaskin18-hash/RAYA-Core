"""Declarative studio controls inside the active REACTOR profile."""

import json
import sqlite3
import tkinter as tk
from tkinter import ttk
from . import dialogs
from . import studio
from .core import Profile, identifier
from .storage import child


def theme(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        ".", background="#061824", foreground="#d0edf5", fieldbackground="#092735"
    )
    style.map(
        ".",
        background=[("active", "#115167"), ("selected", "#145368")],
        foreground=[("disabled", "#78919a"), ("selected", "#e8ffff")],
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "#092735")],
        selectbackground=[("readonly", "#0d3545")],
        selectforeground=[("readonly", "#d0edf5")],
    )
    for pattern, value in (
        ("*background", "#061824"),
        ("*foreground", "#d0edf5"),
        ("*insertBackground", "#54d6ed"),
    ):
        root.option_add(pattern, value)


def profile_path(base, name):
    identifier(name, "profile")
    if name == "default":
        return base
    parent = child(base, "profiles", directory=True)
    parent.mkdir(mode=0o700, exist_ok=True)
    return child(parent, name, directory=True)


def run_profiles(base, open_tools=False):
    from .reactor.live_ui import LiveApp

    while True:
        name = base.get("hud", "active_profile", "default")
        path = profile_path(base.directory, name)
        p = base if path == base.directory else Profile(path)
        try:
            app = LiveApp(p, profile_name=name)
            app.profile_base = base.directory
            if open_tools:
                from .skill_panel import open_lab
                app.root.after_idle(lambda: open_lab(app, app.root))
                open_tools = False
            app.run()
            name = app.next_profile
        finally:
            if p is not base:
                p.db.close()
        if name is None:
            return
        with base.transaction():
            base.put("hud", "active_profile", name)


def switch(app):
    name = dialogs.askstring(
        "Profil değiştir", "Profil adı (ana profil: default)", parent=app.root
    )
    if name:
        try:
            identifier(name, "profile")
            if dialogs.askyesno(
                "Profil değiştir",
                f"Açık oturumlar kapatılıp {name} profili açılsın mı?",
                parent=app.root,
            ):
                path = profile_path(
                    getattr(app, "profile_base", app.profile.directory), name
                )
                candidate = Profile(path)
                candidate.db.close()
                app.next_profile = name
                app.close()
        except (ValueError, OSError, sqlite3.Error) as e:
            app.toast(str(e))


def show_workspace(app, spec):
    from PIL import Image, ImageTk
    from .visual import image_path
    from .reactor.services import protected

    if protected(app.profile, spec):
        app.toast("Korunan içerik")
        return
    studio.validate_workspace(spec)
    app.navigate("İş Akışı")
    old = app.canvas.children.get("workspace")
    if old is not None:
        old.destroy()
    studio_window = app.root.children.get("studio")
    if studio_window is not None:
        studio_window.destroy()
    panel = ttk.Frame(app.canvas, name="workspace", padding=8)
    header = ttk.Frame(panel)
    header.pack(fill="x")
    ttk.Label(header, text=spec["name"]).pack(side="left")
    ttk.Button(header, text="Kapat", command=panel.destroy).pack(side="right")
    viewport = tk.Canvas(panel, highlightthickness=0)
    scroll = ttk.Scrollbar(panel, command=viewport.yview)
    scroll.pack(side="right", fill="y")
    viewport.configure(yscrollcommand=scroll.set)
    viewport.pack(fill="both", expand=True)
    w = ttk.Frame(viewport)
    item_id = viewport.create_window(0, 0, anchor="nw", window=w)
    viewport.bind(
        "<Configure>", lambda e: viewport.itemconfigure(item_id, width=e.width)
    )
    w.bind(
        "<Configure>", lambda e: viewport.configure(scrollregion=viewport.bbox("all"))
    )
    app.place_workspace()
    fields = []

    def components(w, items, path):
        for index, item in enumerate(items):
            ttk.Label(w, text=item["label"]).pack(anchor="w")
            v = item["value"]
            if item["kind"] == "tabs":
                tabs = ttk.Notebook(w)
                tabs.pack(fill="both", expand=True)
                for n, tab in enumerate(v):
                    page = ttk.Frame(tabs, padding=6)
                    tabs.add(page, text=tab["title"])
                    components(
                        page,
                        tab["components"],
                        path + (index, "value", n, "components"),
                    )
            elif item["kind"] == "form":
                field = ttk.Entry(w)
                field.insert(0, v)
                field.pack(fill="x")
                fields.append((path + (index,), field))
            elif item["kind"] == "chart":
                c = tk.Canvas(w, width=340, height=90)
                c.pack()
                lo, hi = min(0, min(v)), max(0, max(v))
                y = lambda n: 84 - 78 * (n - lo) / (hi - lo or 1)
                for i, n in enumerate(v):
                    c.create_rectangle(
                        4 + 332 * i / len(v),
                        y(0),
                        4 + 332 * (i + 1) / len(v),
                        y(n),
                        fill="#27c8df",
                    )
            elif item["kind"] == "progress":
                ttk.Progressbar(w, maximum=100, value=v).pack(fill="x")
            elif item["kind"] == "table":
                table = ttk.Treeview(
                    w,
                    columns=list(range(len(v[0]))),
                    show="headings",
                    height=min(8, len(v)),
                )
                for i, title in enumerate(v[0]):
                    table.heading(i, text=title)
                for row in v[1:]:
                    table.insert("", "end", values=row)
                table.pack(fill="x")
            elif item["kind"] == "action":
                ttk.Button(
                    w, text=item["label"], command=lambda op=v: open_studio(app, op)
                ).pack()
            elif item["kind"] == "preview":
                try:
                    with Image.open(image_path(app.profile, v), formats=["PNG"]) as im:
                        if im.width * im.height > 8_000_000:
                            raise ValueError("Önizleme çok büyük")
                        im.thumbnail((480, 240))
                        photo = ImageTk.PhotoImage(im, master=w)
                    lab = ttk.Label(w, image=photo)
                    lab.image = photo
                    lab.pack()
                except (ValueError, OSError) as e:
                    ttk.Label(w, text=str(e)).pack()
            else:
                ttk.Label(w, text=v, wraplength=480).pack(anchor="w")

    components(w, spec["components"], ())

    def save():
        import copy

        updated = copy.deepcopy(spec)
        for path, field in fields:
            node = updated["components"]
            for key in path:
                node = node[key]
            node["value"] = field.get()
        review(app, "workspace", updated)

    if fields:
        ttk.Button(w, text="Değişiklikleri incele", command=save).pack()


def review(app, op, args):
    try:
        with app.profile.transaction():
            req = studio.plan(app.profile, op, args)
        app.operator.track(req)
        app.operator.offer(req)
    except (ValueError, TypeError, KeyError, OSError) as e:
        app.operator.error(e)


def advanced_studio(app):
    if "studio" in app.root.children:
        app.root.children["studio"].lift()
        return
    w = tk.Toplevel(app.root, name="studio")
    w.title("Çalışma stüdyosu")
    labels = {
        "cinema": "Sinematik sahne",
        "shorts": "Dikey kısa film",
        "stickman": "Çöp adam animasyonu",
        "flow-create": "İş akışı oluştur",
        "flow-rollback": "Adımı geri al",
        "schedule": "Bildirim kuralı",
        "schedule-remove": "Bildirim kuralını kaldır",
        "agents": "Uzman ekibi",
        "gesture": "El hareketleri",
        "camera-devices": "Kamera seçimi",
        "camera": "Kamera analizi",
        "displays": "Ekranlar ve pencereler",
        "screen": "Ekran önizlemesi",
        "ocr": "Ekrandan metin oku",
        "input": "Masaüstü girdisi",
        "workspace": "Çalışma alanı",
    }
    identifiers = {value: key for key, value in labels.items()}
    op = tk.StringVar(w, value=labels["workspace"])
    select = ttk.Combobox(
        w, textvariable=op, values=list(identifiers), state="readonly"
    )
    select.pack(fill="x")
    editor = tk.Text(w, height=16, width=68)
    editor.pack(fill="both", expand=True)

    def example(*_):
        editor.delete("1.0", "end")
        editor.insert(
            "1.0",
            json.dumps(
                studio.example(identifiers[op.get()]), ensure_ascii=False, indent=2
            ),
        )

    select.bind("<<ComboboxSelected>>", example)
    example()

    def submit():
        try:
            review(app, identifiers[op.get()], json.loads(editor.get("1.0", "end")))
        except ValueError as e:
            app.operator.error(e)

    ttk.Button(w, text="İşlemi incele", command=submit).pack(fill="x")

    def dry():
        try:
            args = json.loads(editor.get("1.0", "end"))
            studio.validate(identifiers[op.get()], args)
            app.operator.show(
                {
                    "işlem": op.get(),
                    "izinler": studio.CATALOG[identifiers[op.get()]][1],
                    "plan": args,
                    "yürütülen_adımlar": 0,
                }
            )
        except (ValueError, TypeError, KeyError) as e:
            app.operator.error(e)

    ttk.Button(w, text="Kuru çalıştır", command=dry).pack(fill="x")

    def opened():
        specs = app.profile.all("workspaces")
        app.operator.choose(
            "Çalışma alanı",
            [(k, k) for k in specs],
            lambda k: show_workspace(app, specs[k]),
        )

    ttk.Button(w, text="Kayıtlı çalışma alanları", command=opened).pack(fill="x")
    ttk.Button(
        w,
        text="Bildirim geçmişi",
        command=lambda: app.operator.show(
            studio.command(app.profile, "studio-notifications", {})
        ),
    ).pack(fill="x")

    def flow(command):
        from .flows import control

        def choose(name):
            try:
                with app.profile.transaction():
                    result = control(app.profile, command, {"name": name})
                r = result.get("approval")
                if r and r["state"] == "pending":
                    app.operator.inspect(r["request_id"])
                else:
                    app.operator.show(result["workflow"])
            except ValueError as exc:
                app.operator.error(exc)

        app.operator.choose(
            "İş akışı", [(k, k) for k in app.profile.all("flows")], choose
        )

    row = ttk.Frame(w)
    row.pack()
    for label, cmd in (
        ("Sonraki adım", "flow-next"),
        ("Duraklat", "flow-pause"),
        ("Sürdür", "flow-resume"),
        ("İptal", "flow-cancel"),
    ):
        ttk.Button(row, text=label, command=lambda c=cmd: flow(c)).pack(side="left")
    ttk.Button(w, text="Acil durdur (Ctrl+Shift+Esc)", command=app.stop_studio).pack(
        fill="x"
    )


def open_studio(app, initial="dashboard"):
    from .workbench import open_panel

    open_panel(app, initial)
