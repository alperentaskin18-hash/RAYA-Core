"""A bounded preview worker for the editable procedural timeline."""

import copy
from concurrent.futures import ThreadPoolExecutor
import time
import tkinter as tk
from tkinter import ttk
from . import film


def thumbnail(project, second, overlay=None):
    im = film.preview(project, second, overlay)
    im.thumbnail((525, 295))
    return im


def timeline(app, body, project):
    from PIL import ImageTk
    from .studio_hud import review

    project = copy.deepcopy(project)
    status = ttk.Label(body, text=project.get("title", film.TITLES[project["theme"]]))
    status.pack(anchor="w")
    stage = ttk.Frame(body)
    stage.pack(fill="both", expand=True)
    side = ttk.Frame(stage)
    side.pack(side="left", fill="y")
    scenes = tk.Listbox(side, exportselection=False, height=8, width=24)
    scenes.pack(fill="both", expand=True)
    preview = ttk.Label(stage)
    preview.pack(expand=True)
    fields = ttk.Frame(body)
    fields.pack(fill="x")
    current = 0
    undo = []
    redo = []
    autosave = tk.BooleanVar(body, value=False)

    def save_draft():
        if autosave.get():
            from .reactor.services import protected
            from .core import require

            key = project["name"]
            require(not protected(app.profile, project), "Protected project")
            with app.profile.transaction():
                require(
                    app.profile.get("film_drafts", key)
                    or len(app.profile.all("film_drafts")) < 16,
                    "Taslak sınırı",
                )
                app.profile.put("film_drafts", key, project)

    def remember():
        undo.append(copy.deepcopy(project))
        del undo[:-20]
        redo.clear()

    name = tk.StringVar(body, value=project["name"])
    caption = tk.StringVar(body)
    duration = tk.IntVar(body)
    zoom = tk.DoubleVar(body)
    start_zoom = tk.DoubleVar(body)
    env = tk.StringVar(body)
    transition = tk.StringVar(body)
    aspect = tk.StringVar(body, value=project["aspect"])
    quality = tk.StringVar(body, value=project["quality"])

    def entry(label, var, width, values=None):
        ttk.Label(fields, text=label).pack(side="left")
        widget = (
            ttk.Combobox(
                fields, width=width, textvariable=var, values=values, state="readonly"
            )
            if values
            else ttk.Entry(fields, width=width, textvariable=var)
        )
        widget.pack(side="left", padx=2)

    entry("Ad", name, 15)
    entry("Süre", duration, 4)
    entry("Ortam", env, 8, film.LOCATIONS[project["theme"]])
    entry("Geçiş", transition, 8, ("cut", "dissolve"))
    entry("İlk yakınlık", start_zoom, 4)
    entry("Son", zoom, 4)
    lower = ttk.Frame(body)
    lower.pack(fill="x")
    ttk.Label(lower, text="Altyazı").pack(side="left")
    ttk.Entry(lower, textvariable=caption).pack(side="left", fill="x", expand=True)
    for var, values in (
        (quality, list(film.OUTPUTS)),
        (aspect, ["9:16", "16:9", "1:1"]),
    ):
        ttk.Combobox(
            lower, textvariable=var, width=7, values=values, state="readonly"
        ).pack(side="right")
    cursor = tk.DoubleVar(body, value=0)
    slider = ttk.Scale(
        body,
        variable=cursor,
        from_=0,
        to=sum(s["seconds"] for s in project["scenes"]) - 0.05,
    )
    slider.pack(fill="x")
    assets = app.profile.all("assets")
    media = ttk.Frame(body)
    media.pack(fill="x")
    refs = {}
    selectors = []
    query = tk.StringVar(body)
    ttk.Label(media, text="Varlık ara").pack(side="left")
    search = ttk.Entry(media, width=10, textvariable=query)
    search.pack(side="left")

    def filter_assets(*_):
        text = query.get().strip().casefold()
        for box, suffixes in selectors:
            box.configure(
                values=[
                    "—",
                    *[
                        n
                        for n, v in assets.items()
                        if v["file"].lower().endswith(suffixes)
                        and any(
                            text in str(v[k]).casefold()
                            for k in ("name", "file", "source", "license")
                        )
                    ],
                ]
            )

    search.bind("<KeyRelease>", filter_assets)
    for key, suffixes, title in (
        ("image", (".jpg", ".jpeg", ".png"), "Görsel"),
        ("audio", (".wav",), "Ses"),
    ):
        var = tk.StringVar(body, value=project.get(key, {}).get("name", "—"))
        refs[key] = var
        ttk.Label(media, text=title).pack(side="left")
        box = ttk.Combobox(media, textvariable=var, width=12, state="readonly")
        box.pack(side="left")
        selectors.append((box, suffixes))
    filter_assets()
    cues = tk.BooleanVar(body, value=project.get("scene_cues", False))
    ttk.Checkbutton(media, text="Sahne sesi", variable=cues).pack(side="left")
    action = tk.StringVar(body)
    if project["theme"] == "space":
        ttk.Combobox(
            media,
            textvariable=action,
            values=(
                "walk",
                "run",
                "sit",
                "spar",
                "lift",
                "point",
                "jump",
                "carry",
                "signal",
            ),
            width=10,
            state="readonly",
        ).pack(side="left")
    overlay = film.load_overlay(app.profile, project)

    def update():
        nonlocal overlay
        candidate = copy.deepcopy(project)
        candidate.update(name=name.get(), quality=quality.get(), aspect=aspect.get())
        candidate["scenes"][current].update(
            caption=caption.get(),
            seconds=duration.get(),
            environment=env.get(),
            transition=transition.get(),
            zoom=zoom.get(),
        )
        if start_zoom.get() or "start_zoom" in candidate["scenes"][current]:
            candidate["scenes"][current]["start_zoom"] = start_zoom.get()
        candidate.pop("scene_cues", None)
        if cues.get():
            candidate["scene_cues"] = True
        if project["theme"] == "space":
            candidate["scenes"][current]["action"] = action.get()
        for key, var in refs.items():
            candidate.pop(key, None)
            if var.get() != "—":
                candidate[key] = assets[var.get()]
        film.validate_args("project-save", candidate)
        if candidate.get("image") != project.get("image"):
            overlay = film.load_overlay(app.profile, candidate)
        if project != candidate:
            remember()
        for k in ("image", "audio", "scene_cues"):
            if k not in candidate:
                project.pop(k, None)
        project.update(candidate)
        save_draft()
        slider.configure(to=sum(s["seconds"] for s in project["scenes"]) - 0.05)

    def select(i):
        nonlocal current
        current = i
        row = project["scenes"][i]
        action.set(row["action"])
        duration.set(row["seconds"])
        caption.set(row["caption"])
        env.set(row["environment"])
        zoom.set(row["zoom"])
        start_zoom.set(row.get("start_zoom", 0))
        transition.set(row["transition"])
        cursor.set(sum(s["seconds"] for s in project["scenes"][:i]))

    for i, s in enumerate(project["scenes"]):
        scenes.insert("end", f"{i + 1:02}  {s['caption']}")

    def changed(event):
        if not scenes.curselection():
            return
        try:
            update()
            select(scenes.curselection()[0])
        except (ValueError, tk.TclError) as e:
            status.configure(text=str(e))
            scenes.selection_clear(0, "end")
            scenes.selection_set(current)

    scenes.bind("<<ListboxSelect>>", changed)
    select(0)
    scenes.selection_set(0)
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="film-preview")
    strip = ttk.Frame(side)
    strip.pack(fill="x")

    def jump(index):
        try:
            update()
            select(index)
            scenes.selection_clear(0, "end")
            scenes.selection_set(index)
            scenes.see(index)
        except (ValueError, tk.TclError) as exc:
            status.configure(text=str(exc))

    thumbs = [ttk.Button(strip, width=5) for _ in range(3)]
    for button in thumbs:
        button.pack(side="left")
    strip_task = None
    strip_key = None

    def tiles(snapshot, indices, overlay):
        result = []
        elapsed = [sum(s["seconds"] for s in snapshot["scenes"][:i]) for i in indices]
        for index, at in zip(indices, elapsed):
            image = film.preview(
                snapshot, at + snapshot["scenes"][index]["seconds"] * 0.5, overlay
            )
            image.thumbnail((58, 36))
            result.append(image)
        return result

    future = None
    last = None
    timer = None
    play = False
    stamp = time.monotonic()

    def toggle():
        nonlocal play, stamp
        play = not play
        stamp = time.monotonic()

    def refresh():
        nonlocal future, last, timer, stamp, play, strip_task, strip_key
        try:
            now = time.monotonic()
            if play:
                end = float(slider.cget("to"))
                pos = min(end, cursor.get() + now - stamp)
                cursor.set(pos)
                if pos >= end:
                    play = False
            stamp = now
            if future and future.done():
                image = future.result()
                future = None
                photo = ImageTk.PhotoImage(image, master=preview)
                preview.configure(image=photo)
                preview.image = photo
            first = min(max(0, current - 1), max(0, len(project["scenes"]) - 3))
            indices = tuple(range(first, min(first + 3, len(project["scenes"]))))
            key = (indices, str(project))
            if strip_task and strip_task.done():
                images = strip_task.result()
                strip_task = None
                if key == strip_key:
                    for button, i, image in zip(thumbs, indices, images):
                        photo = ImageTk.PhotoImage(image, master=strip)
                        button.configure(image=photo, command=lambda n=i: jump(n))
                        button.image = photo
            if strip_task is None and key != strip_key:
                strip_key = key
                strip_task = pool.submit(
                    tiles, copy.deepcopy(project), indices, overlay
                )
                for button in thumbs[len(indices) :]:
                    button.pack_forget()
            pos = round(cursor.get(), 1)
            if future is None and pos != last:
                last = pos
                future = pool.submit(thumbnail, copy.deepcopy(project), pos, overlay)
        except (RuntimeError, ValueError, OSError) as exc:
            future = None
            play = False
            status.configure(text=str(exc))
        timer = body.after(90, refresh)

    def release(event):
        if event.widget is preview:
            if timer:
                body.after_cancel(timer)
            pool.shutdown(wait=True, cancel_futures=True)

    preview.bind("<Destroy>", release)

    def apply(op=None):
        nonlocal last
        try:
            update()
            last = None
            scenes.delete(current)
            scenes.insert(current, f"{current + 1:02}  {caption.get()}")
            scenes.selection_set(current)
            if op:
                review(app, op, copy.deepcopy(project))
        except (ValueError, tk.TclError) as e:
            status.configure(text=str(e))

    def redraw():
        nonlocal last, strip_key, overlay
        scenes.delete(0, "end")
        for i, scene in enumerate(project["scenes"]):
            scenes.insert("end", f"{i + 1:02}  {scene['caption']}")
        select(min(current, len(project["scenes"]) - 1))
        scenes.selection_set(current)
        name.set(project["name"])
        quality.set(project["quality"])
        aspect.set(project["aspect"])
        for k, var in refs.items():
            var.set(project.get(k, {}).get("name", "—"))
        cues.set(project.get("scene_cues", False))
        overlay = film.load_overlay(app.profile, project)
        slider.configure(to=sum(s["seconds"] for s in project["scenes"]) - 0.05)
        last = strip_key = None
        save_draft()

    def restore(src, dest):
        if src:
            dest.append(copy.deepcopy(project))
            project.clear()
            project.update(src.pop())
            redraw()

    drag = None

    def press_scene(event):
        nonlocal drag
        drag = scenes.nearest(event.y)

    def release_scene(event):
        nonlocal drag, current
        target = scenes.nearest(event.y)
        if drag is not None and target != drag:
            try:
                update()
                remember()
                project["scenes"].insert(target, project["scenes"].pop(drag))
                current = target
                redraw()
            except (ValueError, tk.TclError) as exc:
                status.configure(text=str(exc))
        drag = None

    scenes.bind("<ButtonPress-1>", press_scene, add="+")
    scenes.bind("<ButtonRelease-1>", release_scene, add="+")
    buttons = ttk.Frame(body)
    buttons.pack(fill="x")
    for label, fn in (
        ("Oynat / duraklat", toggle),
        ("Önizle", apply),
        ("Projeyi kaydet", lambda: apply("project-save")),
        ("Üretimi incele", lambda: apply("project-render")),
        ("Üretimi durdur", app.operator.cancel_active),
    ):
        ttk.Button(buttons, text=label, command=fn).pack(side="left")
    tools = ttk.Frame(body)
    tools.pack(fill="x")
    ttk.Button(tools, text="Geri al", command=lambda: restore(undo, redo)).pack(
        side="left"
    )
    ttk.Button(tools, text="Yinele", command=lambda: restore(redo, undo)).pack(
        side="left"
    )
    ttk.Checkbutton(
        tools,
        text="Düzenlenen sahneleri taslak olarak kaydet",
        variable=autosave,
        command=save_draft,
    ).pack(side="left")
    refresh()
