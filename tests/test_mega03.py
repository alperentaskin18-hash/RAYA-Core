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

        def no_continuation(p, token, route, turn, reply):
            if "continuation" not in turn:
                return exchange(p, token, route, turn, reply)
            if token == "rate-limited":
                raise engine.Rejected(429, "60")
            return {"text": "", "finish_reason": "stop"}

        for token in ("rate-limited", "empty"):
            with (
                patch.object(cloud, "reserve"),
                patch.object(
                    engine, "exchange", side_effect=no_continuation
                ) as transport,
                self.assertRaises(ValueError),
            ):
                engine.execute(
                    self.p,
                    token,
                    dict(content, routes=[reviewed, dict(reviewed, port=444)]),
                    self.p.settings(),
                )
            self.assertEqual(transport.call_count, 2)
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

    def test_google_refresh_binds_subject_and_scope_without_billing_writes(self):
        from raya import vault
        from unittest.mock import MagicMock
        import json

        p = self.p
        for k, v in {
            "ai-gemini": "fixture-model-key",
            "google-billing-read": "fixture-old-token",
            "google-oauth-refresh": "fixture-refresh",
            "google-oauth-client": "fixture-client",
            "google-oauth-sub": "fixture-sub",
        }.items():
            vault.store(p, k, v)
        grant = dict(
            access_token="fixture-new-token",
            token_type="Bearer",
            scope="openid https://www.googleapis.com/auth/cloud-platform.read-only",
        )
        cases = [
            (401, {}),
            (200, grant),
            (200, {"sub": "fixture-sub"}),
            (200, {"parent": "projects/123/locations/global"}),
            (200, {"billingEnabled": False}),
        ]
        seen = []

        def connection(host, timeout):
            status, data = cases.pop(0)
            conn = MagicMock()
            conn.request.side_effect = lambda method, path, **kwargs: seen.append(
                (host, method)
            )
            res = conn.getresponse.return_value.__enter__.return_value
            res.status = status
            res.read.return_value = json.dumps(data).encode()
            return conn

        with patch.object(cloud.http.client, "HTTPSConnection", side_effect=connection):
            result = cloud.google_unbilled(p, dict(provider="gemini", project="123"))
        self.assertTrue(result["unbilled"])
        self.assertEqual(
            seen,
            [
                ("apikeys.googleapis.com", "GET"),
                ("oauth2.googleapis.com", "POST"),
                ("openidconnect.googleapis.com", "GET"),
                ("apikeys.googleapis.com", "GET"),
                ("cloudbilling.googleapis.com", "GET"),
            ],
        )
        self.assertEqual(
            vault.read_secret(p, "google-billing-read"), "fixture-new-token"
        )
        for scope, sub in [
            (grant["scope"], "different"),
            ("https://www.googleapis.com/auth/cloud-platform", "fixture-sub"),
        ]:
            with (
                patch.object(
                    cloud,
                    "google_read_request",
                    side_effect=[
                        dict(
                            grant, scope=scope, access_token="incorrect-account-token"
                        ),
                        dict(sub=sub),
                    ],
                ),
                self.assertRaises(ValueError),
            ):
                cloud.refresh_google_access(p)
            self.assertEqual(
                vault.read_secret(p, "google-billing-read"), "fixture-new-token"
            )

    def test_windows_hotkey_hold_toggle_and_unregister(self):
        import ctypes
        from ctypes import wintypes
        from unittest.mock import MagicMock
        from raya.hotkey import Binding

        fake = MagicMock()

        class Win:
            user32 = fake

        with (
            patch("sys.platform", "win32"),
            patch.object(ctypes, "windll", Win, create=True),
        ):
            for toggle in (False, True):
                binding = Binding("Ctrl+F8", toggle)
                binding.msg.wParam = binding.ident
                fake.PeekMessageW.side_effect = [1, 0, 1]
                fake.GetAsyncKeyState.return_value = 0x8000
                self.assertTrue(binding.poll())
                fake.GetAsyncKeyState.return_value = 0
                self.assertEqual(binding.poll(), toggle)
                self.assertFalse(binding.poll())
                binding.close()
                self.assertFalse(binding.poll())
            self.assertEqual(fake.UnregisterHotKey.call_count, 2)
            fake.RegisterHotKey.return_value = 0
            with self.assertRaisesRegex(ValueError, "Kısayol"):
                Binding("F8", False)

    def test_result_from_other_worker_and_changed_preview(self):
        from raya.reactor.live_ui import LiveApp
        from raya.presentation import preview_bytes
        import hashlib

        p = self.p
        app = LiveApp(p)
        try:
            p.put(
                "requests",
                "other",
                dict(
                    state="completed",
                    destination="diagnostic",
                    operation="diagnose",
                    result={"text": "bellek kontrol edildi"},
                ),
            )
            app.operator.completed_elsewhere()
            app.operator.completed_elsewhere()
            self.assertEqual(app.operator.log.count("bellek kontrol edildi"), 1)
        finally:
            app.close()
        src = p.directory / "report.txt"
        src.write_bytes(b"rapor")
        checksum = hashlib.sha256(b"rapor").hexdigest()
        self.assertEqual(preview_bytes(src, checksum, 64), b"rapor")
        src.write_bytes(b"farkli")
        with self.assertRaisesRegex(ValueError, "değişti"):
            preview_bytes(src, checksum, 64)

    def test_credential_rotation_invalidates_repeat_chat_scope(self):
        from raya import interaction, vault

        req = {
            "operation": "ai-generate",
            "destination": "g",
            "content": {
                "prompt": "metin",
                "zero_cost": True,
                "routes": [{"provider": "gemini", "alias": "g"}],
            },
            "baseline": {},
        }
        self.assertTrue(interaction.repeatable(req))
        vault.store(self.p, "ai-gemini", "fixture-first-key")
        old = interaction.chat_scope(self.p, req)
        vault.store(self.p, "ai-gemini", "fixture-second-key")
        self.assertNotEqual(interaction.chat_scope(self.p, req), old)
        req["content"]["image"] = {"file": "private.png"}
        self.assertFalse(interaction.repeatable(req))

    def test_completed_chart_displays_its_real_artifact_on_home(self):
        from raya import studio
        from raya.core import decide
        from raya.reactor.live_ui import LiveApp

        app = LiveApp(self.p)
        try:
            with self.p.transaction():
                req = studio.plan(
                    self.p, "chart-export", studio.example("chart-export")
                )
            with self.p.transaction():
                receipt = decide(self.p, req["id"], req["digest"], True)
            self.assertEqual(receipt["state"], "completed")
            app.operator.completed_elsewhere()
            app.root.update_idletasks()
            card = app.operator.window.children["artifact"]
            self.assertTrue(card.winfo_ismapped())
            self.assertTrue(
                any(getattr(child, "image", None) for child in card.winfo_children())
            )
            self.assertEqual(app.selected, "Ana Sayfa")
            app.operator.show({"error": "quota"})
            self.assertNotIn("artifact", app.operator.window.children)
        finally:
            app.close()
