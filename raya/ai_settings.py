"""Native profile editor for provider routes, budgets and credentials."""

import tkinter as tk
from tkinter import ttk
from . import dialogs

from . import cloud, engine, vault
from .ai_protocol import HOSTS, LOCAL


def remove_route(root, profile, name):
    original = engine.config(profile)["routes"].get(name)
    if original is None or not dialogs.askyesno(
        "Rotayı kaldır",
        f"{name} rotası kaldırılsın mı? Kayıtlı anahtar korunur.",
        parent=root,
    ):
        return False
    with profile.transaction():
        cfg = engine.config(profile)
        if cfg["routes"].get(name) != original:
            raise ValueError("Rota değişti. Listeyi yenileyin.")
        routes = dict(cfg["routes"])
        del routes[name]
        engine.configure(
            profile,
            dict(
                routes=routes,
                preferred=("auto" if cfg["preferred"] == name else cfg["preferred"]),
            ),
        )
    return True


def open_settings(root, profile, *, initial=None, adding=False, changed=None):
    window = tk.Toplevel(root)
    window.title("AI sağlayıcıları")
    box = ttk.Frame(window, padding=12)
    box.pack(fill="both", expand=True)
    box.columnconfigure(1, weight=1)
    cfg = engine.config(profile)
    routes = dict(cfg["routes"])
    alias = tk.StringVar(
        window, value="" if adding else initial or next(iter(routes), "local")
    )
    provider = tk.StringVar(window)
    model = tk.StringVar(window)
    port = tk.StringVar(window)
    context = tk.StringVar(window)
    features = {name: tk.BooleanVar(window) for name in sorted(engine.FEATURES)}
    offline = tk.BooleanVar(window, value=cfg["offline"])
    preferred = tk.StringVar(window, value=cfg["preferred"])
    limits = {
        key: tk.StringVar(window, value=str(cfg[key]))
        for key in ("max_output_tokens", "budget", "retries")
    }

    def field(row, label, var, options=None, editable=False):
        ttk.Label(box, text=label).grid(row=row, column=0, sticky="w", padx=4, pady=3)
        widget = (
            ttk.Entry(box, textvariable=var)
            if options is None
            else ttk.Combobox(
                box,
                textvariable=var,
                values=options,
                state="normal" if editable else "readonly",
            )
        )
        widget.grid(row=row, column=1, sticky="ew")
        return widget

    picker = field(0, "Rota adı", alias, list(routes), True)
    service = field(1, "Sağlayıcı", provider, list(HOSTS))
    models = field(2, "Model ID • listeden seçin veya yazın", model, [], True)
    port_field = field(3, "Yerel bağlantı noktası", port)
    field(4, "Bağlam sınırı", context)
    options = ttk.Frame(box)
    options.grid(row=5, columnspan=2)
    for name, var in features.items():
        ttk.Checkbutton(
            options,
            text={
                "stream": "Akış",
                "structured": "Yapılandırılmış",
                "tools": "Araçlar",
                "vision": "Görsel analiz",
            }[name],
            variable=var,
        ).pack(side="left")
    field(7, "Tercih edilen rota", preferred, ["auto", *routes], True)
    field(8, "Çıktı token sınırı", limits["max_output_tokens"])
    field(9, "İstek token bütçesi", limits["budget"])
    field(10, "Rota başına deneme", limits["retries"])
    ttk.Checkbutton(box, text="Çevrimdışı (yalnızca yerel)", variable=offline).grid(
        row=11, columnspan=2, sticky="w"
    )

    extra = {}
    for i, key in enumerate(
        ("account", "project", "pool", "credential", "upstream", "responses_url"), 13
    ):
        extra[key] = tk.StringVar(window)
        field(
            i,
            {
                "credential": "Anahtar soneki",
                "upstream": "OmniRoute üst sağlayıcısı",
                "responses_url": "Kayıtlı Responses adresi",
            }.get(
                key,
                {"project": "Proje", "account": "Hesap", "pool": "Havuz"}.get(key, key),
            ),
            extra[key],
        )

    def update_port(*_):
        models.configure(values=())
        port_field.configure(
            state="normal" if provider.get() in (*LOCAL, "omniroute") else "disabled"
        )
        port.set(
            str(engine.port({"provider": provider.get()}))
            if provider.get() in (*LOCAL, "omniroute")
            else ""
        )

    def load(*_):
        route = routes.get(alias.get(), {"provider": "llama.cpp", "model": ""})
        for key, var in extra.items():
            var.set(route.get(key, ""))
        provider.set(route["provider"])
        model.set(route["model"])
        update_port()
        catalog = profile.get("cloud_catalog", alias.get(), {})
        if alias.get() in routes and catalog.get("route") == cloud.binding(route):
            models.configure(values=[m["id"] for m in catalog.get("models", [])])
        if "port" in route:
            port.set(str(route["port"]))
        context.set(str(route.get("context_tokens", 32768)))
        for name, var in features.items():
            var.set(name in route.get("features", []))

    def route_fields():
        r = {
            "provider": provider.get(),
            "model": model.get(),
            "context_tokens": int(context.get()),
            "features": [name for name, var in features.items() if var.get()],
        }
        r.update({key: var.get() for key, var in extra.items() if var.get()})
        if r["provider"] in (*LOCAL, "omniroute"):
            r["port"] = int(port.get())
        return r

    def save():
        try:
            if adding and (not alias.get() or alias.get() in cfg["routes"]):
                raise ValueError("Yeni rota için benzersiz bir ad girin.")
            updated = dict(routes)
            if alias.get():
                updated[alias.get()] = route_fields()
            data = dict(
                routes=updated,
                preferred=preferred.get(),
                offline=offline.get(),
                **{k: int(v.get()) for k, v in limits.items()},
            )
            with profile.transaction():
                if engine.config(profile) != cfg:
                    raise ValueError("Ayarlar değişti. Düzenleyiciyi yeniden açın.")
                if any(vault.contains(data, v) for v in vault.values(profile)):
                    raise ValueError("protected value in settings")
                engine.configure(profile, data)
            if changed:
                changed()
            window.destroy()
        except (ValueError, TypeError, KeyError) as exc:
            dialogs.showerror("Ayarlar", str(exc), parent=window)

    def credential():
        name = provider.get()
        if name == "chatgpt":
            dialogs.showinfo(
                "ChatGPT",
                "AI Merkezi üzerinden kayıtlı hesabınızla oturum açın.",
                parent=window,
            )
            return
        if name in LOCAL:
            dialogs.showinfo(
                "Sağlayıcı anahtarı",
                "Yerel sağlayıcılar API anahtarı kullanmaz.",
                parent=window,
            )
            return
        value = dialogs.askstring(
            "Anahtarı kaydet", name + " API anahtarı", show="*", parent=window
        )
        if value:
            try:
                slot = cloud.key_name(
                    {"provider": name, "credential": extra["credential"].get()}
                )
                if vault.read_secret(profile, slot) and not dialogs.askyesno(
                    "Anahtar", "Bu kayıtlı anahtar değiştirilsin mi?", parent=window
                ):
                    return
                with profile.transaction():
                    vault.store(
                        profile,
                        slot,
                        value,
                    )
                if changed:
                    changed()
            except (ValueError, OSError) as exc:
                dialogs.showerror("Kimlik bilgisi", str(exc), parent=window)

    def remove():
        try:
            if remove_route(window, profile, alias.get()):
                if changed:
                    changed()
                window.destroy()
        except ValueError as exc:
            dialogs.showerror("Rotayı kaldır", str(exc), parent=window)

    if adding:
        picker.configure(values=())
    if initial:
        picker.configure(state="readonly")
    service.bind("<<ComboboxSelected>>", update_port)
    picker.bind("<<ComboboxSelected>>", load)
    load()
    buttons = ttk.Frame(box)
    buttons.grid(row=12, columnspan=2, sticky="ew")
    ttk.Button(buttons, text="API anahtarını sakla", command=credential).pack(
        side="left"
    )
    if not adding:
        ttk.Button(buttons, text="Rotayı kaldır", command=remove).pack(side="left")
    ttk.Button(buttons, text="Ayarları kaydet", command=save).pack(side="right")
