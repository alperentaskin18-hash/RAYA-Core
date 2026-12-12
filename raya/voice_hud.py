"""Consent-scoped voice session. Tk owns UI state; workers never call Tk."""

import contextlib
import json
import queue
import sys
import threading
import time
import tkinter as tk
from collections import deque
from tkinter import ttk
from . import dialogs

from . import engine, voice, voice_audio
from .core import Profile, decide


class VoiceEvents(queue.Queue):
    """Abort capture on overload instead of accumulating audio events or blocking Tk."""

    def __init__(self):
        super().__init__(maxsize=128)
        self.overflow = threading.Event()

    def put(self, item):
        try:
            super().put(item, block=False)
        except queue.Full:
            self.overflow.set()


def _execute_request(directory, req, text, tag, events, auto=False):
    p = Profile(directory)
    try:
        with p.transaction():
            if tag.is_set():
                if p.get("requests", req["id"])["state"] == "pending":
                    decide(p, req["id"], req["digest"], False)
                return
            if auto:
                from .interaction import automatic

                if not automatic(p, p.get("requests", req["id"])):
                    raise ValueError("Ön izin değişti; isteği yeniden inceleyin.")
            result = decide(p, req["id"], req["digest"], True, stop=tag)
        events.put((tag, "receipt", (text, result)))
    finally:
        p.db.close()


def _play_reply(cfg, answer, tag, events):
    def chunks():
        first = True
        with contextlib.closing(voice_audio.local_pcm(cfg, answer, tag)) as pcm:
            for chunk in pcm:
                yield chunk
                if not tag.is_set():
                    from .signal_audio import level

                    events.put(
                        (tag, "play-level", level(chunk[1]) * cfg["volume"] / 100)
                    )
                if first and not tag.is_set():
                    events.put((tag, "speaking", None))
                    first = False

    voice_audio.playback(chunks(), cfg, tag)
    events.put((tag, "played", None))


def open_voice(
    root,
    profile,
    *,
    on_state=None,
    on_wave=None,
    strict_only=False,
    on_live=None,
    embedded=False,
    on_result=None,
    on_meter=None,
):
    # Only one voice session may own this HUD's devices.
    if "voice" in root.children:
        root.children["voice"].lift()
        return
    from . import interaction

    prefs = interaction.settings(profile)
    global_key = None
    if embedded:
        panel = ttk.Frame(root, name="voice", padding=8)
        panel.place(relx=0.5, rely=0.77, anchor="s")
    else:
        panel = tk.Toplevel(root, name="voice")
        panel.title("Konuşma")
    cfg = voice.settings(profile)
    gate = voice.WakeGate(cfg["wake"], cfg["language"])
    status = tk.StringVar(panel, value="Boşta")
    detail = tk.StringVar(panel)
    partial = tk.StringVar(panel)
    draft = tk.StringVar(panel)
    ttk.Label(panel, textvariable=status).pack()
    canvas = tk.Canvas(panel, width=400, height=64, bg="#203344", highlightthickness=0)
    canvas.pack(fill="x")
    ttk.Label(panel, textvariable=partial, wraplength=460).pack()
    ttk.Entry(panel, textvariable=draft, width=60).pack(fill="x")
    ttk.Label(panel, textvariable=detail, wraplength=460).pack()
    row = ttk.Frame(panel)
    row.pack()
    consent = False
    listening = False
    busy = ""
    interrupted_until = 0.0
    held = threading.Event()
    closed = threading.Event()
    turn = threading.Event()
    events = VoiceEvents()
    history = deque(maxlen=4)
    current = None
    pending = None
    workers = []
    timer = None
    born = 0
    last_wave = deque(maxlen=1)

    def state():
        if not closed.is_set():
            value = busy or (
                "Interrupted"
                if time.monotonic() < interrupted_until
                else "Listening"
                if listening
                else "Idle"
            )
            label = {
                "Idle": "Boşta",
                "Listening": "Dinliyor",
                "Thinking": "Düşünüyor",
                "Speaking": "Konuşuyor",
                "Interrupted": "Kesildi",
            }[value]
            if status.get() != label:
                status.set(label)
                if on_state:
                    on_state(value)

    def interrupt():
        nonlocal turn, busy, current, pending, interrupted_until
        if busy or current or pending:
            interrupted_until = time.monotonic() + 0.5
        turn.set()
        if current:
            req = profile.get("requests", current)
            if (
                req
                and req["operation"] == "ai-generate"
                and req["state"] in ("pending", "in_progress")
            ):
                with profile.transaction():
                    try:
                        engine.cancel(profile, current)
                    except ValueError:
                        pass  # Approval completed between inspection and cancellation.
        if pending:
            with profile.transaction():
                if profile.get("requests", pending["id"])["state"] == "pending":
                    decide(profile, pending["id"], pending["digest"], False)
        turn = threading.Event()
        pending = current = None
        busy = ""
        state()

    def run(fn, tag, *args):
        workers[:] = [thread for thread in workers if thread.is_alive()]

        def worker():
            try:
                fn(*args)
            except Exception as exc:
                if not closed.is_set() and not tag.is_set():
                    events.put((tag, "error", str(exc)))

        thread = threading.Thread(target=worker, name="voice-worker")
        thread.start()
        workers.append(thread)

    def receive(kind, value):
        if closed.is_set():
            return
        if kind == "wave":
            last_wave.append(value)
        else:
            events.put((closed, kind, value))

    def preferences():
        from .audio_settings import open_audio_settings

        def update_config(updated):
            nonlocal gate
            cfg.update(updated)
            gate = voice.WakeGate(cfg["wake"], cfg["language"])

        open_audio_settings(panel, profile, update_config)

    def start():
        nonlocal consent, born, global_key
        if consent:
            return
        if "audio_settings" in panel.children:
            panel.children["audio_settings"].lift()
            detail.set("Önce ses ayarlarını kaydedip kapatın.")
            return
        if strict_only and any(
            cfg[k] is not None and not cfg[k + "_id"] for k in ("microphone", "speaker")
        ):
            detail.set(
                "Numarası kayıtlı ses aygıtını ayarlardan yeniden seçip kaydedin."
            )
            return
        mode = (
            "eller serbest kayıt"
            if cfg["hands_free"]
            else "yalnızca bas-konuş sırasında kayıt"
        )
        if embedded and prefs["global_ptt"]:
            mode = prefs["key"] + (
                " ile aç/kapat" if prefs["toggle"] else " basılıyken kayıt"
            )
        if not dialogs.askyesno(
            "Mikrofon izni",
            f"Beş dakika boyunca {mode} için {cfg['microphone']} girişine izin veriyor musunuz? Konuşma yerelde tanınır. Yanıtlar {cfg['speaker']} çıkışından çalınır. İstekler seçili yetki moduna tabidir.",
            parent=panel,
        ):
            return
        if closed.is_set():
            return
        if embedded and prefs["global_ptt"]:
            from .hotkey import SessionKey

            try:
                global_key = SessionKey(prefs["key"], prefs["toggle"])
            except (OSError, ValueError) as exc:
                detail.set(str(exc))
                return
            cfg["hands_free"] = False
        consent = True
        born = time.monotonic()
        start_button.configure(state="disabled")
        settings_button.configure(state="disabled")
        detail.set("Yerel konuşma tanıyıcı yükleniyor…")
        run(voice_audio.capture, closed, dict(cfg), closed, held, receive)

    def press(_):
        if consent and not cfg["hands_free"] and not held.is_set():
            interrupt()
            held.set()

    def approve(req, text):
        nonlocal pending, current, busy
        pending = req
        tag = turn
        auto = embedded and interaction.automatic(profile, req)
        ok = auto or dialogs.askyesno(
            "Sesli işlem onaylansın mı?",
            json.dumps(req, ensure_ascii=True, indent=2),
            parent=panel,
        )
        if tag.is_set() or closed.is_set():
            return
        pending = None
        if not ok:
            with profile.transaction():
                decide(profile, req["id"], req["digest"], False)
            return
        current = req["id"]
        busy = "Speaking" if req["operation"] == "voice-cloud" else "Thinking"
        state()
        if req["operation"] == "copy" and sys.platform == "win32":
            # The Windows clipboard adapter owns a Tk interpreter.
            _execute_request(profile.directory, req, text, tag, events)
        else:
            run(_execute_request, tag, profile.directory, req, text, tag, events, auto)

    def review():
        if not consent or not draft.get().strip() or pending:
            return
        interrupt()
        text = draft.get().strip()
        try:
            with profile.transaction():
                req = voice.propose_turn(profile, text, history)
                if (
                    strict_only
                    and req["operation"] == "ai-generate"
                    and not req["content"].get("zero_cost")
                ):
                    raise ValueError("AI Merkezi: sıkı harcama politikası gerekli.")
            approve(req, text)
        except (ValueError, RuntimeError, OSError) as exc:
            if str(exc) == "no eligible primary route":
                detail.set(
                    "AI Merkezi: rota, katalog ve ücretsiz kullanım kanıtını kontrol edin. Yerel ses testleri ve yerel komutlar kullanılabilir."
                )
            else:
                detail.set(str(exc))

    def receipt(data):
        nonlocal busy, current
        text, result = data
        if on_result:
            on_result(result)
        current = None
        busy = ""
        if result["state"] != "completed" or result["operation"] not in {
            "ai-generate",
            "studio",
        }:
            from .presentation import explain, describe

            detail.set(
                explain(result["error"])
                if result.get("error")
                else describe(result["state"])
            )
        else:
            output = result["result"]
            answer = output.get("text", "") if isinstance(output, dict) else ""
            if result["operation"] == "studio":
                answer = "İşlem tamamlandı. " + str(
                    next(
                        (
                            output[k]
                            for k in (
                                "file",
                                "workspace",
                                "project",
                                "schedule",
                                "saved",
                            )
                            if isinstance(output, dict) and k in output
                        ),
                        result["destination"],
                    )
                )
            if not answer:
                detail.set("Seslendirilebilir yanıt yok")
                state()
                return
            answer = answer[:4096]
            history.append({"user": text, "assistant": answer})
            detail.set(answer)
            if cfg["synthesis"] in voice.CLOUD and strict_only:
                detail.set("Bulut sesi için doğrulanmış ücretsiz rota yok.")
            elif cfg["synthesis"] in voice.CLOUD:
                with profile.transaction():
                    req = voice.propose_cloud(profile, answer)
                approve(req, answer)
            else:
                busy = "Thinking"
                tag = turn

                run(_play_reply, tag, dict(cfg), answer, tag, events)
        state()

    def shutdown():
        nonlocal timer
        if closed.is_set():
            return
        closed.set()
        if global_key:
            global_key.close()
        if on_wave:
            on_wave(())
        if on_state:
            on_state("Idle")
        held.clear()
        if timer is not None:
            panel.tk.call("after", "cancel", timer)
            timer = None
        try:
            interrupt()
        finally:
            for thread in workers:
                thread.join()
            workers.clear()
            history.clear()

    def close():
        shutdown()
        panel.destroy()

    def poll():
        nonlocal listening, busy, timer
        timer = None
        if closed.is_set():
            return
        if events.overflow.is_set():
            close()
            return
        if consent and time.monotonic() - born >= 300:
            close()
            return
        try:
            if global_key:
                if global_key.problem:
                    close()
                    return
                if global_key.held.is_set():
                    press(None)
                else:
                    held.clear()
            for _ in range(32):
                if closed.is_set() or events.empty():
                    break
                tag, kind, value = events.get()
                if tag is not closed and tag is not turn:
                    continue
                if kind == "ready":
                    if not cfg["hands_free"]:
                        talk.configure(state="normal")
                    detail.set(
                        "Uyandırma sözü bekleniyor: “" + cfg["wake"] + "”"
                        if cfg["hands_free"]
                        else "Konuşmak için basılı tutun, bırakın ve inceleyin."
                    )
                elif kind == "microphone":
                    listening = value
                    if not value:
                        last_wave.clear()
                        if on_wave:
                            on_wave(())
                elif kind == "partial":
                    if (
                        not cfg["hands_free"]
                        or gate.split(value) is not None
                        or time.monotonic() < gate.armed_until
                    ):
                        partial.set(value)
                        if busy and cfg["hands_free"]:
                            interrupt()
                elif kind == "final":
                    text = (
                        gate.accept(value, time.monotonic())
                        if cfg["hands_free"]
                        else value
                    )
                    partial.set("")
                    if text:
                        interrupt()
                        draft.set(text)
                        detail.set("Göndermeden önce metni inceleyin.")
                        if global_key:
                            review()
                elif kind == "receipt":
                    receipt(value)
                elif kind == "play-level":
                    if on_meter:
                        on_meter(value)
                elif kind == "speaking":
                    busy = "Speaking"
                elif kind == "played":
                    busy = ""
                elif kind == "error":
                    from .presentation import explain
                    from .reactor.services import visible

                    detail.set(explain(str(visible(profile, value))))
                    if on_state:
                        on_state("Error")
                    busy = ""
                    if tag is closed:
                        listening = False
                        last_wave.clear()
                        if on_wave:
                            on_wave(())
                        talk.configure(state="disabled")
                state()
            state()
            if last_wave:
                points = last_wave.pop()
                if on_wave and listening:
                    on_wave(points)
                width = max(1, canvas.winfo_width() - 1)
                coords = [
                    n
                    for i, s in enumerate(points)
                    for n in (width * i / (len(points) - 1), 32 - 30 * s / 32768)
                ]
                canvas.delete("wave")
                canvas.create_line(*coords, fill="#96d9ca", tags="wave")
        except (ValueError, OSError, RuntimeError) as exc:
            detail.set(str(exc))
            busy = ""
            state()
        if not closed.is_set():
            timer = panel.tk.call("after", 30, poll_command)

    if on_live:
        aliases = [
            k
            for k, r in engine.config(profile)["routes"].items()
            if r["provider"] == "gemini"
        ]
        if aliases:

            def start_live():
                if busy or consent:
                    detail.set("Önce yerel ses oturumunu bitirin.")
                    return
                alias = prefs["voice"]
                if alias not in aliases:
                    detail.set(
                        "Ayarlar → Etkileşim bölümünde Gemini ses rotasını seçin."
                    )
                    return
                close()
                on_live("canlı ses " + alias + " 30 " + prefs["speaker"])

            ttk.Button(row, text="Gemini Live", command=start_live).pack(side="left")
    settings_button = ttk.Button(row, text="Ayarlar", command=preferences)
    settings_button.pack(side="left")
    start_button = ttk.Button(row, text="Oturumu etkinleştir", command=start)
    start_button.pack(side="left")
    talk = ttk.Button(row, text="Bas ve konuş", state="disabled")
    talk.pack(side="left")
    talk.bind("<ButtonPress-1>", press)
    talk.bind("<ButtonRelease-1>", lambda _: held.clear())
    panel.bind("<FocusOut>", lambda _: held.clear())
    ttk.Button(row, text="İsteği incele", command=review).pack(side="left")
    ttk.Button(row, text="Kes", command=interrupt).pack(side="left")
    ttk.Button(row, text="Oturumu bitir", command=close).pack(side="left")
    if not embedded:
        panel.protocol("WM_DELETE_WINDOW", close)

    def destroyed(event):
        if event.widget is panel:
            shutdown()

    panel.bind("<Destroy>", destroyed)
    # Tcl owns the callback until panel.destroy(). Scheduling its name avoids
    # a recursive Python closure that cyclic GC could finalize on any thread.
    poll_command = panel.register(poll)
    poll()
