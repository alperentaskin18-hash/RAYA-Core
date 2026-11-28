"""HUD interactions and deterministic PortAudio fixtures, without cloud inference."""

import contextlib
import os
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
import weakref
from array import array
from collections import deque
from types import SimpleNamespace
from unittest.mock import patch

from raya import audio_settings, cloud, engine, vault, voice, voice_audio
from raya.core import Profile
from raya.reactor import services
from raya.reactor.live_ui import LiveApp


def device(i, name, ins, outs):
    return dict(
        index=i,
        name=name,
        host="WASAPI",
        inputs=ins,
        outputs=outs,
        default_input=i == 1,
        default_output=i == 2,
    )


ROWS = [device(1, "USB microphone", 1, 0), device(2, "Headphones", 0, 2)]
gui = unittest.skipUnless(
    os.name == "nt" or os.environ.get("DISPLAY"), "Tk display required"
)


def pump(root, condition):
    limit = time.monotonic() + 3
    while time.monotonic() < limit:
        root.update()
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError("GUI transition timed out")


class InteractionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.p = Profile(directory.name)
        self.addCleanup(self.p.db.close)

    def test_device_identity_direction_and_disconnect(self):
        with patch.object(voice_audio, "devices", return_value=ROWS):
            for key, row in zip(("microphone", "speaker"), ROWS):
                choices = audio_settings.device_choices(ROWS, key)
                self.assertEqual(
                    list(choices.values()), [(row["index"], voice_audio.device_id(row))]
                )
                cfg = voice.configure(
                    self.p, {key: row["index"], key + "_id": voice_audio.device_id(row)}
                )
                self.assertEqual(voice_audio.selected_device(cfg, key), row["index"])
        replacement = device(1, "Different mic", 1, 0)
        with patch.object(voice_audio, "devices", return_value=[replacement]):
            with self.assertRaisesRegex(ValueError, "ayrıldı"):
                voice_audio.selected_device(cfg, "microphone")
        self.assertEqual(voice.settings(self.p), cfg)
        with self.assertRaises(ValueError):
            voice.configure(self.p, {"volume": 101})
        with self.assertRaisesRegex(ValueError, "Vosk"):
            voice.configure(self.p, {"language": "tr"})
        with self.assertRaisesRegex(ValueError, "Türkçe"):
            voice_audio.Decoder(
                dict(cfg, recognizer="vosk", language="tr", asr_model="")
            )
        self.assertEqual(voice_audio.selected_device(voice.DEFAULT, "speaker"), None)

    def test_windows_shared_mixer_uses_selected_speaker(self):
        queried = []

        def query(device, kind):
            queried.append((device, kind))
            return {"hostapi": 1}

        sd = SimpleNamespace(
            query_devices=query,
            query_hostapis=lambda: [{"name": "MME"}, {"name": "Windows WASAPI"}],
            WasapiSettings=lambda **kwargs: kwargs,
        )
        with patch.object(voice_audio.sys, "platform", "win32"):
            self.assertEqual(
                voice_audio.output_options(sd, 7),
                {"extra_settings": {"auto_convert": True}},
            )
        self.assertEqual(queried, [(7, "output")])

    def test_local_audio_tests_release_streams_and_use_selected_volume(self):
        handles, samples = [], []
        started = threading.Event()

        class Output:
            def __init__(self, **kw):
                self.device = kw["device"]
                handles.append(self)

            def start(self):
                pass

            def write(self, pcm):
                samples.extend(array("h", pcm))

            def stop(self):
                pass

            def abort(self):
                pass

            def close(self):
                handles.remove(self)

        class Input:
            def __init__(self, **kw):
                self.kw = kw
                self.active = True

            def __enter__(self):
                handles.append(self)
                self.kw["callback"](
                    array("h", [3200] * voice.FRAME).tobytes(),
                    voice.FRAME,
                    None,
                    SimpleNamespace(input_overflow=False),
                )
                started.set()
                return self

            def __exit__(self, *args):
                handles.remove(self)

        class AudioError(Exception):
            pass

        sd = SimpleNamespace(
            _initialized=1,
            _initialize=lambda: None,
            _terminate=lambda: None,
            RawInputStream=Input,
            RawOutputStream=Output,
            PortAudioError=AudioError,
            check_output_settings=lambda **kw: None,
            check_input_settings=lambda **kw: None,
            query_hostapis=lambda: [{"name": "WASAPI"}],
            default=SimpleNamespace(device=(1, 2)),
            query_devices=lambda *args: {"default_samplerate": 48000, "hostapi": 0}
            if args
            else [
                dict(
                    name=r["name"],
                    hostapi=0,
                    max_input_channels=r["inputs"],
                    max_output_channels=r["outputs"],
                )
                for r in [device(0, "unused", 0, 0), *ROWS]
            ],
        )
        with patch.dict(sys.modules, {"sounddevice": sd}):
            self.assertEqual(voice_audio.devices(refresh=True)[1:], ROWS)
            cfg = dict(
                voice.DEFAULT,
                microphone=1,
                microphone_id=voice_audio.device_id(ROWS[0]),
                speaker=2,
                speaker_id=voice_audio.device_id(ROWS[1]),
                volume=25,
            )
            stop = threading.Event()
            levels = deque(maxlen=1)
            voice_audio.test_audio("speaker", cfg, stop, levels)
            self.assertEqual(len(samples), 28800)
            self.assertEqual(max(samples), 1200)
            work = threading.Thread(
                target=voice_audio.test_audio, args=("microphone", cfg, stop, levels)
            )
            work.start()
            try:
                self.assertTrue(started.wait(1))
                self.assertEqual(handles[0].kw["device"], 1)
                self.assertEqual(list(levels), [3200])
                with self.assertRaisesRegex(ValueError, "durdurun"):
                    voice_audio.devices(refresh=True)
            finally:
                stop.set()
                work.join(2)
            self.assertFalse(work.is_alive())
            self.assertFalse(handles)
            self.assertEqual(voice_audio._audio_clients, 0)
            with patch.object(
                sd,
                "check_input_settings",
                side_effect=AudioError("invalid sample rate"),
            ):
                with self.assertRaisesRegex(AudioError, "sample rate"):
                    voice_audio.test_audio("microphone", cfg, stop, levels)
            self.assertEqual(voice_audio._audio_clients, 0)

    @gui
    def test_async_enumeration_persistence_test_consent_and_close(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        release, started, capturing, closed = (threading.Event() for _ in range(4))

        def scan(refresh):
            started.set()
            if not release.wait(2):
                raise ValueError("scan waited for Tk")
            return ROWS

        def capture(kind, cfg, stop, levels):
            self.assertEqual(kind, "microphone")
            self.assertEqual(cfg["microphone"], 1)
            levels.append(850)
            capturing.set()
            if stop.wait(2):
                closed.set()

        with (
            patch.object(voice_audio, "devices", scan),
            patch.object(voice_audio, "test_audio", capture),
        ):
            center = audio_settings.open_audio_settings(root, self.p)
            self.assertTrue(started.wait(1))
            root.after(5, release.set)
            pump(root, lambda: center.worker is None)
            self.assertEqual(len(center.choices["microphone"]), 1)
            for key in ("microphone", "speaker"):
                center.fields[key].set(next(iter(center.choices[key])))
                center.pick(key)
            center.fields["volume"].set("23")
            center.save()
            cfg = voice.settings(self.p)
            self.assertEqual(
                (cfg["microphone"], cfg["speaker"], cfg["volume"]), (1, 2, 23)
            )
            center.list_devices([])
            self.assertIn("ayrı", center.fields["microphone"].get().lower())
            center.start("microphone")
            self.assertFalse(capturing.is_set())
            center.list_devices(ROWS)
            with patch("tkinter.messagebox.askyesno", lambda *a, **kw: False):
                center.start("microphone")
                self.assertIsNone(center.worker)
            with patch("tkinter.messagebox.askyesno", lambda *a, **kw: True):
                center.start("microphone")
                self.assertTrue(capturing.wait(1))
                pump(root, lambda: float(center.meter["value"]) == 850)
            center.window.destroy()
            self.assertTrue(closed.is_set())
            self.assertFalse(center.worker.is_alive())
            again = audio_settings.open_audio_settings(root, self.p)
            pump(root, lambda: again.worker is None)
            self.assertIn("USB microphone", again.fields["microphone"].get())
            again.reset()
            self.assertEqual(voice.settings(self.p), cfg)
            again.save()
            self.assertIsNone(voice.settings(self.p)["microphone"])
            again.window.destroy()

    @gui
    def test_closed_controllers_release_widgets_and_resize_timers_on_owner(self):
        app = LiveApp(self.p)
        self.addCleanup(app.close)
        root = app.root
        app.resize(None)
        superseded = app.layout_after
        app.layout()
        self.assertNotIn(superseded, root.tk.call("after", "info"))
        app.operator.show("test")
        with patch.object(voice_audio, "devices", lambda refresh: ROWS):
            center = audio_settings.open_audio_settings(root, self.p)
            pump(root, lambda: center.worker is None)
        app.resize(None)
        pending = (app.layout_after, app.anim_after, app.metric_after)
        finalized = []

        def track(widget):
            weakref.finalize(widget, lambda: finalized.append(threading.get_ident()))
            return weakref.ref(widget)

        refs = [
            track(w)
            for w in (
                root,
                app.canvas,
                app.entry,
                app.operator.box,
                center.window,
                center.meter,
                center.connection,
                *center.fields.values(),
            )
        ]
        app.close()
        self.assertTrue(set(pending).isdisjoint(root.tk.call("after", "info")))
        del root
        # Both controllers are still reachable, as they can be in a traceback.
        self.assertTrue(all(ref() is None for ref in refs))
        self.assertEqual(finalized, [threading.get_ident()] * len(refs))

    @gui
    def test_provider_hitboxes_editor_catalog_menu_and_removal(self):
        initial = {"provider": "omniroute", "model": "auto/best-coding", "port": 20128}
        with self.p.transaction():
            engine.configure(self.p, {"routes": {"saved": initial}})
            vault.store(self.p, "ai-omniroute", "original-credential")
            self.p.put(
                "cloud_catalog",
                "saved",
                {
                    "route": cloud.binding(initial),
                    "models": [{"id": "second"}],
                    "state": "ready",
                },
            )
        services.prefs(self.p, fullscreen=False)
        app = LiveApp(self.p)
        self.addCleanup(app.close)

        def click(x, y):
            u, v = app.xy(x, y)
            app.canvas.event_generate("<Button-1>", x=round(u), y=round(v))
            app.root.update()

        def editor():
            return next(
                w
                for w in app.root.winfo_children()
                if w.winfo_class() == "Toplevel" and w.title() == "AI sağlayıcıları"
            )

        def grid(box, row):
            return box.grid_slaves(row=row, column=1)[0]

        def button(box, label):
            return next(c for c in box.winfo_children() if c.cget("text") == label)

        for size in ("850x650", "1350x770"):
            app.root.geometry(size)
            app.root.update()
            app.layout()
            click(465, 383)
            box = editor().winfo_children()[0]
            self.assertEqual(grid(box, 0).get(), "")
            if size.startswith("850"):
                editor().destroy()
                continue
            grid(box, 0).set("extra")
            grid(box, 1).set("groq")
            grid(box, 1).event_generate("<<ComboboxSelected>>")
            grid(box, 2).set("sample")
            buttons = box.grid_slaves(row=12)[0]

            def key(*args, **kwargs):
                self.assertEqual(kwargs["show"], "*")
                return "sample-key-only"

            with patch("tkinter.simpledialog.askstring", key):
                button(buttons, "API anahtarını sakla").invoke()
            button(buttons, "Ayarları kaydet").invoke()
        self.assertIn("extra", app.data["routes"])
        self.assertEqual(engine.config(self.p)["routes"]["saved"], initial)
        calls = []

        def control(cmd, args, complete):
            calls.append((cmd, args))

        def menu(index, y):
            with patch.object(tk.Menu, "tk_popup", lambda m, *xy: m.invoke(index)):
                click(472, y)

        with patch.object(app.operator, "control", control):
            menu(1, 430)
            menu(2, 430)
        self.assertEqual(
            calls,
            [
                ("cloud-discover", {"route": "extra"}),
                ("cloud-quota", {"route": "extra"}),
            ],
        )
        menu(0, 479)
        box = editor().winfo_children()[0]
        self.assertEqual(grid(box, 0).get(), "saved")
        self.assertIn("second", grid(box, 2).cget("values"))
        grid(box, 2).set("second")
        button(box.grid_slaves(row=12)[0], "Ayarları kaydet").invoke()
        self.assertEqual(engine.config(self.p)["routes"]["saved"]["model"], "second")
        for answer in (False, True):
            with patch("tkinter.messagebox.askyesno", lambda *args, **kw: answer):
                menu(4, 430)
            self.assertEqual("extra" in app.data["routes"], not answer)
        self.assertEqual(vault.read_secret(self.p, "ai-groq"), "sample-key-only")
        self.assertEqual(
            vault.read_secret(self.p, "ai-omniroute"), "original-credential"
        )
        self.assertTrue(cloud.strict(self.p))
        with self.assertRaises(ValueError):
            services.command(self.p, "hello")
        self.assertFalse(self.p.all("requests"))

    @gui
    def test_reactor_voice_wave_review_reply_interrupt_and_denied_route(self):
        route = {"provider": "openrouter", "model": "demo:free"}
        with self.p.transaction():
            engine.configure(self.p, {"offline": False, "routes": {"r": route}})
            vault.store(self.p, "ai-openrouter", "fixture-credential")
            voice.configure(
                self.p,
                {
                    "hands_free": True,
                    "speaker": 2,
                    "speaker_id": voice_audio.device_id(ROWS[1]),
                },
            )
        services.prefs(self.p, fullscreen=False)
        app = LiveApp(self.p)
        self.addCleanup(app.close)
        emitters = []
        stopped = threading.Event()
        played = []
        states = []

        def capture(cfg, stop, held, emit):
            emitters.append(emit)
            emit("ready", True)
            emit("microphone", True)
            stop.wait(5)

        def synth(cfg, answer, stop):
            self.assertEqual(answer, "response")
            for _ in range(2):
                yield 16000, bytes(640)

        def playback(chunks, cfg, stop):
            with contextlib.closing(chunks):
                next(chunks)
                next(chunks)
                played.append(cfg["speaker"])
                if stop.wait(3):
                    stopped.set()

        track = app.voice_changed

        def state(value):
            states.append(value)
            track(value)

        commands = iter([False, True, True])
        with (
            patch.object(app, "voice_changed", state),
            patch.object(voice_audio, "capture", capture),
            patch.object(voice_audio, "local_pcm", synth),
            patch.object(voice_audio, "playback", playback),
            patch(
                "tkinter.messagebox.askyesno", lambda *args, **kwargs: next(commands)
            ),
            patch.object(
                engine, "exchange", return_value={"text": "response", "usage": {}}
            ) as exchange,
        ):
            app.root.geometry("+0+0")
            pump(
                app.root,
                lambda: app.canvas.winfo_viewable()
                and app.canvas.winfo_width() > 1
                and app.layout_after is None,
            )
            x, y = map(round, app.xy(1283, 806))
            self.assertTrue(
                0 <= app.canvas.winfo_rootx() + x < app.root.winfo_screenwidth()
            )
            self.assertTrue(
                0 <= app.canvas.winfo_rooty() + y < app.root.winfo_screenheight()
            )
            app.canvas.event_generate("<Button-1>", x=x, y=y, when="tail")
            app.canvas.event_generate("<ButtonRelease-1>", x=x, y=y, when="tail")
            pump(app.root, lambda: "voice" in app.root.children)
            panel = app.root.children["voice"]
            buttons = {
                w.cget("text"): w for w in panel.winfo_children()[-1].winfo_children()
            }
            buttons["Oturumu etkinleştir"].invoke()
            self.assertFalse(emitters)
            buttons["Oturumu etkinleştir"].invoke()
            pump(app.root, lambda: "Listening" in states)
            points = [0, 24000, -24000, 0] * 8
            emitters[0]("wave", points)
            pump(app.root, lambda: app.wave == points)
            emitters[0]("final", "hey raya hello")
            draft = next(
                w for w in panel.winfo_children() if w.winfo_class() == "TEntry"
            )
            pump(app.root, lambda: draft.get() == "hello")
            buttons["İsteği incele"].invoke()
            exchange.assert_not_called()
            self.assertFalse(self.p.all("requests"))
            with (
                self.p.transaction(),
                patch.object(
                    cloud,
                    "get_json",
                    side_effect=[
                        (
                            {
                                "data": [
                                    {
                                        "id": "demo:free",
                                        "pricing": {"prompt": "0", "completion": "0"},
                                    }
                                ]
                            },
                            {},
                        ),
                        ({"data": {"is_free_tier": True}}, {}),
                    ],
                ),
            ):
                cloud.discover(self.p, "r")
            buttons["İsteği incele"].invoke()
            pump(app.root, lambda: "Speaking" in states)
            self.assertEqual(played, [2])
            self.assertIn("Thinking", states)
            buttons["Kes"].invoke()
            self.assertTrue(stopped.wait(1))
            self.assertIn("Interrupted", states)
            buttons["Oturumu bitir"].invoke()
            self.assertEqual(app.wave, ())
            self.assertEqual(app.voice_state, "Idle")
