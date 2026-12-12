"""Reviewed desktop preferences and the bounded local-operation grant."""

from .core import require
from . import studio, engine

MODES = ("MANUEL", "AKILLI", "OTOMATİK")
SAFE = {
    "chart-export",
    "ocr-check",
    "document-ocr",
    "analyze-document",
    "engineering-impact",
    "evolution-health",
    "evolution-capabilities",
    "dependency-check",
    "workspace",
}


def text_route(p, cfg):
    preferred = cfg["preferred"]
    if (
        preferred == "auto"
        and "freegemini" in cfg["routes"]
        and "text" not in p.get("interaction", "settings", {})
    ):
        return "freegemini"
    return preferred


def settings(p):
    cfg = engine.config(p)
    preferred = text_route(p, cfg)
    return {
        **dict(
            mode="MANUEL",
            text=preferred,
            voice="gemini-live",
            language="tr",
            speaker="Charon",
            key="F8",
            toggle=False,
            global_ptt=False,
        ),
        **p.get("interaction", "settings", {}),
        "text": preferred,
    }


def validate_args(op, a):
    from .live_session import VOICES
    from .hotkey import chord

    require(
        set(a)
        == {
            "mode",
            "text",
            "voice",
            "language",
            "speaker",
            "key",
            "toggle",
            "global_ptt",
        }
        and a["mode"] in MODES
        and a["language"] in ("tr", "en")
        and a["speaker"] in VOICES
        and type(a["toggle"]) is bool
        and type(a["global_ptt"]) is bool,
        "Geçersiz etkileşim ayarı",
    )
    chord(a["key"])


def perform(p, op, a, check, emit):
    with p.transaction():
        check()
        cfg = engine.config(p)
        routes = cfg["routes"]
        require(a["text"] == "auto" or a["text"] in routes, "Metin rotası bulunamadı.")
        require(
            a["voice"] == "gemini-live"
            or routes.get(a["voice"], {}).get("provider") == "gemini",
            "Ses için Gemini rotasını seçin.",
        )
        require(
            a["voice"] != a["text"]
            and (
                a["voice"] not in routes or routes[a["voice"]]["provider"] == "gemini"
            ),
            "Metin ve ses rotalarını ayrı seçin.",
        )
        if a["text"] != cfg["preferred"]:
            engine.configure(p, {"preferred": a["text"]})
        p.put("interaction", "settings", a)
        p.put("interaction", "epoch", studio.epoch(p))
        p.put("hud_routes", "voice", a["voice"])
    return {"saved": "Etkileşim ayarları", "mode": a["mode"]}


def automatic(p, req):
    from . import cloud

    cfg = settings(p)
    if (
        not req
        or req["state"] != "pending"
        or cfg["mode"] == "MANUEL"
        or p.get("interaction", "epoch") != studio.epoch(p)
    ):
        return False
    if req["operation"] == "ai-generate":
        return bool(
            cloud.strict(p)
            and repeatable(req)
            and p.get("chat_grants", chat_scope(p, req)) == studio.epoch(p)
        )
    if req["operation"] != "studio":
        return False
    op = req["destination"]
    if op == "engineering-repair":
        level = p.get("evolution", "config", {})
        return (
            cfg["mode"] == "OTOMATİK"
            and level.get("level", 0) >= 3
            and level.get("epoch") == studio.epoch(p)
        )
    if op == "workspace" and p.get("workspaces", req["content"]["name"]):
        return False
    return op in SAFE and req["content"].get("destination", "exports") == "exports"


def chat_scope(p, req):
    from .cloud import credential_stamp
    from .core import digest

    return digest(
        [
            req["operation"],
            req["destination"],
            req["content"],
            req["baseline"],
            [credential_stamp(p, route) for route in req["content"]["routes"]],
        ]
    )


def repeatable(req):
    if req["operation"] != "ai-generate":
        return False
    a = req["content"]
    return (
        a.get("zero_cost")
        and len(a["routes"]) == 1
        and not any(a.get(k) for k in ("image", "tools", "tool_results", "schema"))
    )


def panel(app):
    import tkinter as tk
    from tkinter import ttk
    from .live_session import VOICES
    from .studio_hud import review

    p = app.profile
    old = app.root.children.get("interaction")
    if old:
        old.lift()
        return
    frame = ttk.Frame(app.root, name="interaction", padding=10)
    frame.place(relx=0.5, rely=0.48, anchor="center")
    cfg = settings(p)
    routes = engine.config(p)["routes"]
    vars = {}
    for i, (key, title, options) in enumerate(
        [
            ("mode", "Yetki", MODES),
            ("text", "Metin rotası", ["auto", *routes]),
            (
                "voice",
                "Canlı ses rotası",
                list(
                    dict.fromkeys(
                        [
                            "gemini-live",
                            *[
                                k
                                for k, r in routes.items()
                                if r["provider"] == "gemini"
                            ],
                        ]
                    )
                ),
            ),
            ("language", "Canlı konuşma dili", ("tr", "en")),
            ("speaker", "Canlı ses", VOICES),
            ("key", "Global bas-konuş tuşu", None),
        ]
    ):
        ttk.Label(frame, text=title).grid(row=i, column=0, sticky="w")
        v = vars[key] = tk.StringVar(frame, value=cfg[key])
        field = (
            ttk.Entry(frame, textvariable=v)
            if options is None
            else ttk.Combobox(frame, textvariable=v, values=options, state="readonly")
        )
        field.grid(row=i, column=1)
    for i, (key, title) in enumerate(
        [
            ("global_ptt", "Oturum izninden sonra global tuşu etkinleştir"),
            ("toggle", "Her basışta aç / kapat"),
        ],
        6,
    ):
        vars[key] = tk.BooleanVar(frame, value=cfg[key])
        ttk.Checkbutton(frame, text=title, variable=vars[key]).grid(
            row=i, columnspan=2, sticky="w"
        )

    def save():
        args = {k: v.get() for k, v in vars.items()}
        review(app, "interaction-settings", args)
        frame.destroy()

    ttk.Button(frame, text="Ayarları incele", command=save).grid(row=9, column=0)
    ttk.Button(frame, text="Kapat", command=frame.destroy).grid(row=9, column=1)
