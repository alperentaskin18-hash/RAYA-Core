import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from raya import ai_protocol as wire, cloud, engine
from raya.core import Profile


class Mega03(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.p = Profile(Path(folder.name))
        self.addCleanup(self.p.db.close)

    def test_gemini_length_requires_one_fresh_reservation(self):
        route = dict(provider="gemini", model="fixture")
        engine.configure(self.p, dict(routes={"g": route}, offline=False, retries=0))
        reviewed = dict(route, alias="g", port=443, reservation=512)
        content = dict(
            routes=[reviewed],
            budget=4096,
            retries=0,
            zero_cost=True,
            gemini_continuations=1,
            stream=False,
            schema=None,
            tools=[],
            tool_results=[],
            prompt="say hi",
            max_output_tokens=128,
        )

        def exchange(p, token, route, turn, reply):
            first = "continuation" not in turn
            reply.chat(
                {
                    "choices": [
                        {
                            "message": {"content": "Mer" if first else "haba"},
                            "finish_reason": "length" if first else "stop",
                        }
                    ]
                },
                False,
            )
            return reply.result(turn)

        with (
            patch.object(cloud, "reserve") as reserve,
            patch.object(engine, "exchange", side_effect=exchange),
        ):
            output = engine.execute(self.p, "fixture", content, self.p.settings())
        self.assertEqual(
            (output["text"], output["attempts"], reserve.call_count), ("Merhaba", 2, 2)
        )
        with (
            patch.object(cloud, "reserve", side_effect=[None, ValueError("quota")]),
            patch.object(engine, "exchange", side_effect=exchange),
        ):
            with self.assertRaisesRegex(ValueError, "kota"):
                engine.execute(self.p, "exhausted", content, self.p.settings())
        reply = wire.Reply(lambda _: None)
        reply.finish = "length"
        with self.assertRaises(wire.IncompleteReply):
            reply.result(content)

    def test_catalog_refresh_respects_offline_age_and_lease(self):
        route = dict(provider="gemini", model="fixture")
        engine.configure(self.p, dict(routes={"g": route}, offline=False))
        old = {"time": 1, "state": "ready", "route": cloud.binding(route), "models": []}
        self.p.put("cloud_catalog", "g", old)

        def discover(p, alias):
            self.assertEqual(cloud.discover(p, alias)["state"], "refreshing")
            current = dict(old, time=1001)
            p.put("cloud_catalog", alias, current)
            return current

        with (
            patch.object(cloud.time, "time", return_value=1001),
            patch.object(cloud, "_discover_result", side_effect=discover) as read,
        ):
            cloud.discover(self.p, "g", automatic=True)
            cloud.discover(self.p, "g", automatic=True)
            read.assert_called_once()
            engine.configure(self.p, {"offline": True})
            self.p.put("cloud_catalog", "g", old)
            cloud.discover(self.p, "g", automatic=True)
            read.assert_called_once()

    def test_native_preferences_and_global_chord(self):
        from raya import interaction, live_session, hotkey, studio

        engine.configure(
            self.p,
            dict(
                routes={
                    k: dict(provider="gemini", model=m)
                    for k, m in [("freegemini", "text"), ("gemini-live", "native")]
                }
            ),
        )
        options = dict(
            interaction.settings(self.p),
            text="freegemini",
            mode="AKILLI",
            key="Ctrl+F8",
        )
        interaction.perform(self.p, "interaction-settings", options, lambda: None, None)
        req = live_session.proposal(self.p, "gemini-live")
        self.assertEqual(
            (req["content"]["language"], req["content"]["voice"]), ("tr", "Charon")
        )
        self.assertEqual(engine.config(self.p)["preferred"], "freegemini")
        self.assertEqual(hotkey.chord("Ctrl+F8"), (2, 119))
        self.assertEqual(hotkey.chord("Mouse5"), (0, 6))
        with self.assertRaises(ValueError):
            hotkey.chord("A")
        self.assertTrue(
            interaction.automatic(self.p, studio.plan(self.p, "ocr-check", {}))
        )
        for op in (
            "gemini-live",
            "file-copy",
            "official-doc",
            "install-ocr-tur",
            "update-stage",
            "engineering-repair",
            "interaction-settings",
            "ocr",
            "screen",
        ):
            self.assertFalse(interaction.automatic(self.p, dict(req, destination=op)))
        studio.halt(self.p)
        self.assertFalse(
            interaction.automatic(self.p, studio.plan(self.p, "ocr-check", {}))
        )

    def test_embedded_result_and_voice(self):
        import tkinter as tk
        from raya.reactor.live_ui import LiveApp
        from raya.voice_hud import open_voice

        app = LiveApp(self.p)
        try:
            app.operator.show(dict(state="completed", result={"text": "deneme sonucu"}))
            open_voice(app.root, self.p, embedded=True)
            self.assertNotIsInstance(app.operator.window, tk.Toplevel)
            self.assertNotIsInstance(app.root.children["voice"], tk.Toplevel)
            self.assertIn("deneme sonucu", app.operator.box.get("1.0", "end"))
            app.voice_changed("Listening")
            app.draw_wave([0, 8192, -4096])
            small = app.canvas.coords("mic_ring")
            app.draw_wave([0, 30000])
            self.assertGreater(app.canvas.coords("mic_ring")[2], small[2])
        finally:
            app.close()
