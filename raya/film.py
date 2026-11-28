"""Offline story planning and scene rendering with three explicit subject grammars."""

import math
import re
from .core import identifier, require, text_field
from . import media_studio

TITLES = {
    "space": "Relay on the Moon",
    "tides": "One tide, two clocks",
    "storm": "Before the rain returns",
}
MEDIA = {"space": "stickman", "tides": "shorts", "storm": "cinema"}
LOCATIONS = {
    "space": ("hangar", "surface", "crater"),
    "tides": ("shore", "orbit", "harbor", "chart"),
    "storm": ("ridge", "forest", "rain"),
}
CAPTIONS = {
    "space": [
        "The receiver falls silent.",
        "Mira lifts the spare relay.",
        "Sol spots a path across the dust.",
        "A jump clears the sunken rail.",
        "They carry the relay to the rim.",
        "A pulse returns to Earth.",
    ],
    "tides": [
        "Where did the pier go?",
        "Look at the waterline.",
        "The buoy rises first.",
        "A second mark disappears.",
        "The shore moves inland.",
        "One harbor, two clocks.",
        "Follow the moon.",
        "Gravity pulls the sea.",
        "Earth turns beneath it.",
        "A crest reaches the bay.",
        "The gauge keeps time.",
        "The moon moves on.",
        "Now watch the steps.",
        "The water hesitates.",
        "The first step returns.",
        "A rock breaks through.",
        "The mooring slackens.",
        "Sand holds a new line.",
        "Put both marks together.",
        "The crest came earlier.",
        "The trough came later.",
        "The cycle keeps moving.",
        "The pier never moved.",
        "The sea did.",
    ],
    "storm": [
        "A pale ridge catches the last light.",
        "Wind moves down into the pines.",
        "The valley disappears behind rain.",
        "Dawn returns to the ridge.",
    ],
}
OUTPUTS = {"720p": 720, "1080p": 1080, "4K": 2160}


def template(theme, seconds=60, captions=None):
    require(
        theme in MEDIA and type(seconds) is int and 4 <= seconds <= 120,
        "Unknown subject or duration",
    )
    captions = captions or CAPTIONS[theme]
    if seconds < len(captions):
        captions = [
            captions[round(i * (len(captions) - 1) / (seconds - 1))]
            for i in range(seconds)
        ]
    scenes = []
    for i, caption in enumerate(captions):
        env = LOCATIONS[theme][i * len(LOCATIONS[theme]) // len(captions)]
        if theme == "storm" and i == len(captions) - 1:
            env = "ridge"
        scenes.append(
            dict(
                seconds=(i + 1) * seconds // len(captions)
                - i * seconds // len(captions),
                caption=caption,
                environment=env,
                action=("walk", "lift", "point", "jump", "carry", "signal")[i % 6]
                if theme == "space"
                else "pan",
                zoom=round(0.06 + 0.025 * (i % 4), 3),
                transition="dissolve" if i else "cut",
            )
        )
    return dict(
        name={"space": "moon-relay", "tides": "tidal-clocks", "storm": "rain-line"}[
            theme
        ],
        theme=theme,
        aspect="9:16" if theme == "tides" else "16:9",
        quality="1080p" if theme == "tides" else "720p",
        fps=24,
        destination="exports",
        scenes=scenes,
    )


def parse(text):
    normal = text.strip(". ").lower().replace("i\u0307", "i")
    from . import story_language as tr

    special = re.fullmatch(
        r"(\d+) saniyelik (teleskop|deniz feneri|sis) filmi (?:oluştur|hazırla)", normal
    )
    if special:
        theme, name, title, captions = tr.STORIES[special[2]]
        return dict(
            template(theme, int(special[1]), captions),
            name=name,
            title=title,
            language="tr",
            motif=special[2],
        )
    eng = re.fullmatch(
        r"create (?:a |an )?(\d+)[- ]second (stickman|cinematic|vertical|shorts) video about (space|tides|a storm|storm)( and save it to my desktop)?",
        normal,
    )
    tur = re.fullmatch(
        r"(\d+) saniyelik (uzay|gelgit|fırtına) (çöp adam|dikey|sinematik) film(?:i)? (?:oluştur|hazırla)( ve masaüstüne kaydet)?",
        normal,
    )
    if eng:
        seconds, kind, theme, dest = eng.groups()
        theme = theme.removeprefix("a ")
        kind = {"cinematic": "cinema", "vertical": "shorts"}.get(kind, kind)
    elif tur:
        seconds, theme, kind, dest = tur.groups()
        theme = {"uzay": "space", "gelgit": "tides", "fırtına": "storm"}[theme]
        kind = {"çöp adam": "stickman", "dikey": "shorts", "sinematik": "cinema"}[kind]
    else:
        return None
    require(
        MEDIA[theme] == kind, "Bu konu ve motor birleşimi için çevrimdışı şablon yok"
    )
    cfg = template(theme, int(seconds), tr.CAPTIONS[theme] if tur else None)
    if tur:
        cfg.update(language="tr", title=tr.TITLES[theme])
    if dest:
        cfg["destination"] = "desktop"
    return cfg


def validate_args(op, a):
    require(
        {"name", "theme", "scenes", "aspect", "quality", "fps", "destination"}
        <= a.keys()
        <= {
            "name",
            "theme",
            "scenes",
            "aspect",
            "quality",
            "fps",
            "destination",
            "image",
            "audio",
            "scene_cues",
            "title",
            "language",
            "motif",
        },
        "Invalid project fields",
    )
    identifier(a["name"], "project")
    require(a.get("language", "en") in ("tr", "en"), "Invalid caption language")
    text_field(a.get("title", "Film"), "film title", 64)
    if "motif" in a:
        from .story_language import STORIES

        require(
            a["motif"] in STORIES and STORIES[a["motif"]][0] == a["theme"],
            "Unsupported scene motif",
        )
    theme = a["theme"]
    require(
        theme in MEDIA
        and a["aspect"] in ("16:9", "9:16", "1:1")
        and a["quality"] in OUTPUTS
        and a["fps"] in (12, 24, 30)
        and a["destination"] in ("exports", "desktop"),
        "Invalid project format",
    )
    if "scene_cues" in a:
        require(
            a["scene_cues"] is True and "audio" not in a,
            "Choose scene cues or imported audio",
        )
    for kind in ("audio", "image"):
        if kind in a:
            from .asset_library import validate_args as validate_asset

            validate_asset("asset-register", a[kind])
            require(
                a[kind]["file"].lower().endswith(".wav") == (kind == "audio"),
                "Wrong asset type",
            )
    scenes = a["scenes"]
    require(isinstance(scenes, list) and 1 <= len(scenes) <= 30, "1–30 scenes required")
    for s in scenes:
        require(
            isinstance(s, dict)
            and {"seconds", "caption", "environment", "zoom", "transition", "action"}
            <= s.keys()
            <= {
                "seconds",
                "caption",
                "environment",
                "zoom",
                "start_zoom",
                "transition",
                "action",
            }
            and s["environment"] in LOCATIONS[theme],
            "Unsupported scene",
        )
        require(
            type(s["seconds"]) is int
            and 1 <= s["seconds"] <= 120
            and s["transition"] in ("cut", "dissolve")
            and type(s["zoom"]) in (int, float)
            and 0 <= s["zoom"] <= 0.4
            and type(s.get("start_zoom", 0)) in (int, float)
            and 0 <= s.get("start_zoom", 0) <= 0.4,
            "Invalid scene timing",
        )
        require(
            s["action"]
            in (
                (
                    "walk",
                    "run",
                    "sit",
                    "spar",
                    "lift",
                    "point",
                    "jump",
                    "carry",
                    "signal",
                )
                if theme == "space"
                else ("pan",)
            ),
            "Unsupported action",
        )
        text_field(s["caption"], "caption", 120)
    require(sum(s["seconds"] for s in scenes) <= 120, "Project exceeds two minutes")


def dimensions(a, edge):
    wide = round(edge * 16 / 9 / 2) * 2
    return {"9:16": (edge, wide), "16:9": (wide, edge), "1:1": (edge, edge)}[
        a["aspect"]
    ]


def space(scene, i, t, u):
    from PIL import Image, ImageDraw
    from .motion import draw_rig

    env = scene["environment"]
    im = Image.new("RGB", (960, 540), "#10162b")
    d = ImageDraw.Draw(im)
    for j in range(95):
        x = (j * 137 - int(t * 2)) % 960
        y = (j * j * 13) % 315
        d.ellipse((x, y, x + 2, y + 2), fill="#a6bdd0")
    d.ellipse((670, 38, 785, 153), fill="#b6e8df")
    d.arc((678, 62, 774, 140), 20, 153, fill="#509ca2", width=12)
    if env == "hangar":
        for x in range(-20, 1000, 150):
            d.polygon(
                [(x, 0), (x + 15, 0), (x + 54, 300), (x + 37, 300)], fill="#435168"
            )
        d.rectangle((0, 288, 960, 540), fill="#354253")
    else:
        for z, color in enumerate(("#46556e", "#586578", "#87929d")):
            pts = [
                (
                    x,
                    282
                    + 45 * z
                    + 32 * math.sin((x + t * (z + 1) * 2) / (102 - z * 15) + z),
                )
                for x in range(-10, 980, 6)
            ]
            d.polygon([(0, 540), *pts, (960, 540)], fill=color)
        if env == "crater":
            d.ellipse((550, 357, 913, 428), fill="#465268", outline="#a9a2a0", width=5)
    action = scene["action"]
    travel = action in ("walk", "run", "spar", "carry", "jump")
    x = 185 + u * 200
    for k, (offset, accent) in enumerate(((0, "#ffab60"), (220, "#a8efff"))):
        ground = 425 - (64 * math.sin(math.pi * u) if action == "jump" else 0)
        position = x + offset
        if action == "spar":
            position = x + (max(75, 220 - 145 * math.sin(math.pi * u)) if k else 0)
        reach = (
            max(0, math.sin(t * 4 + k * math.pi))
            if action == "spar"
            else 0.85
            if action in ("lift", "point", "carry", "signal")
            else 0
        )
        hand = draw_rig(
            d,
            position,
            ground,
            t * (1.7 if action == "run" else 1) + 0.25 * k,
            float(travel),
            reach,
            action == "signal",
            0.9 if k else 1,
            pose=action,
            accent=accent,
        )
        d.rounded_rectangle(
            (x + offset - 11, ground - 113, x + offset + 9, ground - 95), 4, fill=accent
        )
        if k == 0 and action in ("lift", "carry", "signal"):
            d.rectangle(
                (hand[0] - 10, hand[1] - 13, hand[0] + 14, hand[1] + 8), fill="#ffe45e"
            )
    return im


def scene_image(a, i, t):
    from PIL import Image, ImageDraw, ImageOps
    from .motion import font
    from .shorts import plate, paragraph
    from .cinema import frame

    s = a["scenes"][i]
    u = min(1, t / s["seconds"])
    if a["theme"] == "space":
        im = space(s, i, t, u)
    elif a["theme"] == "tides":
        im = plate(
            i,
            dict(
                s,
                title=(
                    ("Yükseliş", "Dönüş", "Kıyıya dönüş")
                    if a.get("language") == "tr"
                    else ("The rising tide", "The turning tide", "The returning shore")
                )[min(2, 3 * i // len(a["scenes"]))],
                scene=s["environment"],
            ),
            t,
            heading=a.get("title", TITLES["tides"]),
            series=f"{'KIYI GÜNLÜĞÜ' if a.get('language') == 'tr' else 'TIDE LOG'}   /   {i + 1:02} · {len(a['scenes']):02}",
            animated=True,
        )
    else:
        im = frame(
            t,
            u,
            dict(
                title_card=False,
                grade="dawn" if i == len(a["scenes"]) - 1 else "dusk",
                travel=220 + i * 120,
                wind=1 + i * 0.4,
            ),
        )
        # Remove the legacy film's title area before composing the new sequence.
        im = im.crop((0, 80, im.width, im.height - 80))
        d = ImageDraw.Draw(im, "RGBA")
        if s["environment"] in ("forest", "rain"):
            for j in range(34):
                x = (j * 57 - int(t * 10)) % (im.width + 60) - 30
                y = im.height * 0.58 + (j * 17) % 85
                d.polygon(
                    [(x, y - 45), (x - 24, y + 45), (x + 24, y + 45)],
                    fill=(22, 48, 55, 220),
                )
        if s["environment"] == "rain":
            for j in range(180):
                x = (j * 97 - int(t * 80)) % im.width
                y = (j * 37 + int(t * 280)) % im.height
                d.line((x, y, x - 6, y + 14), fill=(190, 217, 220, 120))
    motif = a.get("motif")
    if motif:
        layer = Image.new("RGBA", im.size)
        fx = ImageDraw.Draw(layer)
        w, h = im.size
        if motif == "teleskop":
            x, y = 690, 350
            angle = -0.4 - 0.4 * u
            fx.line((x, y, x - 40, y + 70), fill="#748a96", width=7)
            fx.line((x, y, x + 42, y + 70), fill="#748a96", width=7)
            fx.line(
                (x - 20, y + 8, x + 90 * math.cos(angle), y + 90 * math.sin(angle)),
                fill="#d3a950",
                width=19,
            )
        elif motif == "deniz feneri":
            x, y = w * 0.78, h * 0.49
            fx.polygon(
                [(x - 14, y + 57), (x + 16, y + 57), (x + 8, y), (x - 8, y)],
                fill="#ffe2b8",
            )
            fx.polygon(
                [
                    (x, y),
                    (x - 220 * math.cos(t * 2), y - 35),
                    (x - 220 * math.cos(t * 2), y + 14),
                ],
                fill=(255, 238, 150, 100),
            )
        else:
            for band in range(7):
                x = int((t * 25 + band * 167) % (w + 180)) - 100
                fx.ellipse(
                    (x, h * 0.38 + band * 8, x + 230, h * 0.51 + band * 8),
                    fill=(220, 237, 239, 65),
                )
        im = Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")
    size = dimensions(a, 540)
    if a["theme"] == "tides" and a["aspect"] != "9:16":
        canvas = Image.new("RGB", size, "#102631")
        mini = ImageOps.contain(im, size)
        canvas.paste(mini, ((size[0] - mini.width) // 2, 0))
        im = canvas
    else:
        im = ImageOps.fit(im, size)
    if a["theme"] != "tides" or "start_zoom" in s:
        begin = s.get("start_zoom", 0)
        z = (begin + (s["zoom"] - begin) * u) * 0.5
        w, h = im.size
        im = im.crop((int(w * z), int(h * z), w - int(w * z), h - int(h * z))).resize(
            size
        )
    if a["theme"] != "tides":
        h, w = im.height, im.width
        d = ImageDraw.Draw(im, "RGBA")
        d.rectangle((0, h - 85, w, h), fill=(7, 17, 28, 215))
        d.text(
            (24, h - 74),
            a.get("title", TITLES[a["theme"]]).upper(),
            font=font(15),
            fill="#94d9d0",
        )
        paragraph(d, (24, h - 49), s["caption"], 22, w - 48, "#fff5df")
    return im


def preview(a, t, overlay=None):
    from PIL import Image

    for i, s in enumerate(a["scenes"]):
        if t < s["seconds"] or i == len(a["scenes"]) - 1:
            break
        t -= s["seconds"]
    im = scene_image(a, i, t)
    if i and t < 0.35 and s["transition"] == "dissolve":
        im = Image.blend(
            scene_image(a, i - 1, a["scenes"][i - 1]["seconds"]), im, t / 0.35
        )
    if overlay is not None:
        im.paste(overlay, (im.width - overlay.width - 16, 16), overlay)
    return im


def load_overlay(p, a):
    if "image" not in a:
        return None
    from .asset_library import checked
    from PIL import Image
    import io

    with Image.open(io.BytesIO(checked(p, a["image"])), formats=["JPEG", "PNG"]) as im:
        require(im.width * im.height <= 8_000_000, "Asset exceeds pixel limit")
        im.thumbnail((128, 128))
        return im.convert("RGBA")


def scene_audio(scenes, folder, check):
    """Write one short original chime for each scene, with silence in between."""
    import struct
    import wave

    path = folder / "scene-cues.wav"
    rate = 16000
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        for index, scene in enumerate(scenes):
            check()
            count = rate // 5
            hz = (330, 440, 495, 550)[index % 4]
            samples = (
                int(
                    4400
                    * math.sin(2 * math.pi * hz * i / rate)
                    * math.sin(math.pi * i / count) ** 2
                )
                for i in range(count)
            )
            output.writeframesraw(struct.pack(f"<{count}h", *samples))
            pending = rate * scene["seconds"] - count
            while pending:
                check()
                block = min(rate, pending)
                output.writeframesraw(bytes(2 * block))
                pending -= block
    return ["-i", str(path), "-c:a", "aac"]


def perform(p, op, a, check, emit):
    for kind in ("image", "audio"):
        if kind in a:
            require(
                p.get("assets", a[kind]["name"]) == a[kind],
                "Register and review asset provenance first",
            )
    if op == "project-save":
        with p.transaction():
            check()
            require(
                p.get("film_projects", a["name"]) or len(p.all("film_projects")) < 32,
                "Project limit",
            )
            p.put("film_projects", a["name"], a)
        return {
            "project": a["name"],
            "scenes": len(a["scenes"]),
            "next": "Önizle, sonra üretimi onayla",
        }
    seconds = sum(s["seconds"] for s in a["scenes"])
    overlay = load_overlay(p, a)
    audio = None
    if "audio" in a:
        from .shorts import audio_args

        audio = lambda tmp: audio_args(p, a["audio"], tmp)

    elif a.get("scene_cues"):
        audio = lambda tmp: scene_audio(a["scenes"], tmp, check)

    def frame(t, u, _):
        if emit and int(t * a["fps"]) % a["fps"] == 0:
            emit(f"{int(t)} / {seconds} s\n")
        return preview(a, t, overlay)

    result = media_studio.render(
        p,
        op,
        dict(name=a["name"], seconds=seconds, fps=a["fps"], format="mp4"),
        check,
        frame,
        dimensions(a, 540),
        dimensions(a, OUTPUTS[a["quality"]]),
        audio=audio,
    )
    result["assets"] = [a[k] for k in ("image", "audio") if k in a]
    if a["destination"] == "desktop":
        result["next"] = "Masaüstü aktarımı için dosyayı seçip ayrıca onaylayın"
    return result


def provider_plan(p, prompt):
    from . import cloud, engine

    require(cloud.strict(p), "Strict free admission required")

    def obj(props):
        return dict(
            type="object",
            properties=props,
            required=list(props),
            additionalProperties=False,
        )

    string = {"type": "string"}
    integer = {"type": "integer"}
    schema = obj(
        dict(
            name=string,
            theme=dict(type="string", enum=list(MEDIA)),
            scenes=dict(
                type="array",
                items=obj(
                    dict(
                        seconds=integer,
                        caption=string,
                        environment=string,
                        zoom=dict(type="number"),
                        transition=string,
                        action=string,
                    )
                ),
            ),
            aspect=string,
            quality=string,
            fps=integer,
            destination=dict(type="string", enum=["exports"]),
        )
    )
    import json

    contract = json.dumps(
        {
            "subjects": MEDIA,
            "environments": LOCATIONS,
            "max_scenes": 30,
            "duration_limit_seconds": 120,
            "actions": "walk/run/sit/spar/lift/point/jump/carry/signal for space, pan otherwise",
            "target": "Return a renderable film specification only",
            "user": prompt,
        },
        ensure_ascii=False,
    )
    r = engine.prepare(p, dict(prompt=contract, schema=schema, task_kind="reasoning"))
    p.put("film_proposals", r["id"], True)
    return r


def accept_provider_plan(p, token):
    from . import studio

    r = p.get("requests", token)
    require(
        p.get("film_proposals", token)
        and r
        and r["state"] == "completed"
        and r["operation"] == "ai-generate",
        "Completed film-planning receipt required",
    )
    spec = r["result"].get("structured")
    validate_args("project-save", spec)
    return studio.plan(p, "project-save", spec)
