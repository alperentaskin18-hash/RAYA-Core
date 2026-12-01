"""Local operator view; network operations run only on explicit request."""

import json
import time
import tkinter as tk
from tkinter import ttk
from . import dialogs

from . import cloud, engine, vault
from .ai_settings import open_settings
from .control import action


def open_center(root, p, *, background=None, changed=None):
    if "cloud" in root.children:
        root.children["cloud"].lift()
        return
    panel = tk.Toplevel(root, name="cloud")
    panel.title("AI kontrol merkezi")
    box = ttk.Frame(panel, padding=8)
    box.pack(fill="both", expand=True)
    state = tk.StringVar(panel)
    ttk.Label(box, textvariable=state).pack(anchor="w")
    row = ttk.Frame(box)
    row.pack(fill="x")
    alias = tk.StringVar(panel)
    routes = ttk.Combobox(row, textvariable=alias, state="readonly")
    routes.pack(side="left")
    view = tk.StringVar(panel, value="Genel bakış")
    sections = ttk.Combobox(
        box,
        textvariable=view,
        state="readonly",
        values=(
            "Genel bakış",
            "Katalog",
            "Kotalar",
            "Geçmiş",
            "Sıralama",
            "Görevler",
            "Hesaplar",
        ),
    )
    sections.pack(anchor="w")
    metric = tk.StringVar(panel)
    ttk.Label(box, textvariable=metric).pack(anchor="w")
    bar = ttk.Progressbar(box, maximum=100)
    bar.pack(fill="x")
    output = tk.Text(box, width=92, height=24, wrap="word")
    output.pack(fill="both", expand=True)
    deadline = 0
    timer = None

    def show(value):
        output.configure(state="normal")
        output.delete("1.0", "end")
        if any(vault.contains(value, secret) for secret in vault.values(p)):
            value = "[redacted]"
        output.insert("1.0", json.dumps(value, ensure_ascii=False, indent=2)[:131072])
        output.configure(state="disabled")

    def refresh(*unused):
        nonlocal deadline
        data = cloud.report(p)
        state.set(
            "Sıkı sıfır maliyet modu etkin"
            if data["strict"]
            else "Eski profil • geliştirme için sıkı modu etkinleştirin"
        )
        names = list(data["routes"])
        routes.configure(values=names)
        if names and alias.get() not in names:
            alias.set(names[0])
        route = data["routes"].get(alias.get(), {})
        pool = data["pools"].get(route.get("pool"), {})
        windows = pool.get("manual_windows", {})
        value = next(iter(windows.items()), None)
        bar["value"] = (
            100 * min(1, value[1]["used"] / max(1, value[1]["limit"])) if value else 0
        )
        sample = pool.get("provider_snapshot") or {}
        observed = sample.get("time", time.time())
        headers = sample.get("headers", {})
        resets = [
            cloud.reset_time(headers.get("x-ratelimit-reset-" + k), observed)
            for k in ("requests", "tokens")
        ]
        deadline = max(
            [sample.get("cooldown_until", 0)] + [r for r in resets if r is not None]
        )
        metric.set(
            f"{value[0]}: {value[1]['used']} / {value[1]['limit']} (yerel sınır)"
            if value
            else "Paylaşılan kalan kota bilinmiyor"
        )
        if not value:
            for unit in ("tokens", "requests"):
                cap = headers.get("x-ratelimit-limit-" + unit, "")
                left = headers.get("x-ratelimit-remaining-" + unit, "")
                if cap.isdecimal() and int(cap) > 0 and left.isdecimal():
                    metric.set(f"{left} / {cap} {unit} kaldı • sağlayıcı ölçümü")
                    bar["value"] = 100 * max(0, int(cap) - int(left)) / int(cap)
                    break
        display = {
            "Genel bakış": data["routes"],
            "Kotalar": {"pools": data["pools"], "sources": data["quota_sources"]},
            "Geçmiş": data["history"],
            "Sıralama": data["rankings"],
            "Görevler": data["tasks"],
        }
        if view.get() == "Katalog":
            show(action(p, "cloud-catalog", {}))
        elif view.get() == "Hesaplar":
            show(action(p, "cloud-accounts", {}))
        else:
            show(display[view.get()])

    def execute(cmd, params=None):
        try:
            if params is None:
                raw = dialogs.askstring(
                    cmd, "Parametreler (JSON)", initialvalue="{}", parent=panel
                )
                if raw is None:
                    return
                params = json.loads(raw)
            if background:

                def complete(value):
                    if panel.winfo_exists():
                        refresh()
                        show(value)

                background(cmd, params, complete)
                return
            with p.transaction():
                if any(vault.contains(params, v) for v in vault.values(p)):
                    raise ValueError("protected value in command")
                result = action(p, cmd, params)
            refresh()
            show(result)
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as e:
            dialogs.showerror("Bulut denetimi", str(e), parent=panel)

    def credential():
        r = engine.config(p)["routes"].get(alias.get())
        if not r:
            return
        name = cloud.key_name(r)
        secret = dialogs.askstring("Sağlayıcı anahtarı", name, show="*", parent=panel)
        if secret:
            try:
                with p.transaction():
                    vault.store(p, name, secret)
            except (ValueError, OSError) as e:
                dialogs.showerror("Kimlik bilgisi", str(e), parent=panel)

    def routes_changed():
        refresh()
        if changed:
            changed()

    ttk.Button(
        row,
        text="Rotalar",
        command=lambda: open_settings(panel, p, changed=routes_changed),
    ).pack(side="left")
    ttk.Button(row, text="Anahtarı sakla", command=credential).pack(side="left")
    ttk.Button(
        row,
        text="Bağlan ve keşfet",
        command=lambda: execute("cloud-discover", {"route": alias.get()}),
    ).pack(side="left")
    ttk.Button(row, text="Kullanımı yenile", command=refresh).pack(side="left")
    ttk.Button(
        row, text="Sıkı modu etkinleştir", command=lambda: execute("cloud-init", {})
    ).pack(side="left")
    if background:
        ttk.Button(
            row,
            text="Google okuma izni",
            command=lambda: execute("cloud-google-login", {}),
        ).pack(side="left")
    actions = (
        "cloud-catalog",
        "cloud-accounts",
        "cloud-register",
        "cloud-login",
        "cloud-refresh",
        "cloud-switch",
        "cloud-logout",
        "cloud-quota",
        "cloud-limits",
        "cloud-observation",
        "cloud-eval",
        "cloud-score",
        "dev-start",
        "dev-step",
        "dev-review",
        "dev-cancel",
        "dev-rollback",
        "dev-status",
    )
    selected = tk.StringVar(panel, value="cloud-catalog")
    controls = ttk.Frame(box)
    controls.pack(fill="x")
    ttk.Combobox(
        controls, textvariable=selected, values=actions, state="readonly"
    ).pack(side="left")
    ttk.Button(controls, text="Çalıştır", command=lambda: execute(selected.get())).pack(
        side="left"
    )
    countdown = ttk.Label(controls)
    countdown.pack(side="right")

    def tick():
        nonlocal timer
        countdown.configure(
            text=f"Sıfırlama / bekleme: {max(0, int(deadline - time.time()))} s"
            if deadline
            else "Sağlayıcı sıfırlama zamanı bilinmiyor"
        )
        timer = panel.tk.call("after", 1000, tick_name)

    def destroyed(event):
        if event.widget is panel and timer is not None:
            panel.tk.call("after", "cancel", timer)

    tick_name = panel.register(tick)
    panel.bind("<Destroy>", destroyed)
    routes.bind("<<ComboboxSelected>>", refresh)
    sections.bind("<<ComboboxSelected>>", refresh)
    refresh()
    tick()
