import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from raya import evolution, studio, voice, live_session
from raya.core import Profile, decide
from raya.reactor.services import command


class EvolutionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Profile(Path(tmp.name) / "profile")
        self.addCleanup(self.p.db.close)

    def op(self, op, args, allow=True):
        with self.p.transaction():
            req = studio.plan(self.p, op, args)
        with self.p.transaction():
            return decide(self.p, req["id"], req["digest"], allow)

    def test_default_observation_reversible_repair_and_retrieval(self):
        self.assertFalse(evolution.observe(self.p)["catalog_valid"])
        evolution.tick(self.p)
        self.assertIsNone(self.p.get("evolution", "catalog"))
        self.assertEqual(
            self.op("evolution-config", dict(level=2, repair_catalog=True), False)[
                "state"
            ],
            "denied",
        )
        self.assertEqual(
            self.op("evolution-repair", {})["result"]["previous_successes"], 0
        )
        self.assertTrue(evolution.observe(self.p)["catalog_valid"])
        self.op("evolution-undo", {})
        self.assertEqual(
            self.op("evolution-repair", {})["result"]["previous_successes"], 1
        )
        self.assertEqual(len(evolution.report(self.p)["recent"]), 3)

    def test_dedup_and_safe_skill_basis(self):
        self.assertEqual(
            self.op("evolution-skill", {"name": "health"})["state"], "failed"
        )
        self.op("evolution-skill", {"name": "health"})
        self.assertEqual(list(self.p.all("faults").values())[0]["count"], 2)
        for _ in range(2):
            self.op("evolution-health", {})
        self.assertEqual(
            self.op("evolution-skill", {"name": "health"}, False)["state"], "denied"
        )
        self.assertEqual(
            self.op("evolution-skill", {"name": "health"})["state"], "completed"
        )
        self.assertIn("rss", self.op("evolution-use", {"name": "health"})["result"])

    def test_live_voice_admission_before_devices(self):
        with patch("raya.voice_audio.audio_client", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                live_session.proposal(self.p, "absent")
            r = self.op(
                "gemini-live",
                dict(route="gemini", seconds=5, voice="Kore", binding="0" * 64),
            )
            self.assertEqual(r["state"], "failed")

    def test_input_gain_clipping_and_manual_gain(self):
        from array import array
        from raya.signal_audio import InputGain

        block = array("h", [200] * voice.FRAME).tobytes()
        gain = InputGain(dict(gain_db=12))
        pcm, m = gain.process(block)
        self.assertTrue(790 < voice.analyze(pcm)[0] < 802)
        self.assertEqual(m["clipped"], 0)
        _, m = gain.process(array("h", [20000] * voice.FRAME).tobytes())
        self.assertEqual(m["clipped"], voice.FRAME)

    def test_spoken_proposals_cannot_self_authorize(self):
        receipts = {}
        with self.assertRaises(ValueError):
            live_session.local_tool(self.p, receipts, "approve", {"id": "x"})
        proposal = live_session.local_tool(
            self.p,
            receipts,
            "request_local_task",
            {"kind": "chart", "values": [7, 12, 3]},
        )
        key = proposal["request"]
        before = live_session.local_tool(self.p, receipts, "task_status", {"id": key})
        self.assertEqual(before["state"], "pending")
        with self.p.transaction():
            decide(self.p, key, self.p.get("requests", key)["digest"], True)
        after = live_session.local_tool(self.p, receipts, "task_status", {"id": key})
        self.assertEqual(after["state"], "completed")
        self.assertTrue((self.p.directory / "exports" / after["file"]).is_file())

    def test_selective_file_grant_and_unchanged_artifact(self):
        from raya import files

        folder = self.p.directory.parent / "custom"
        folder.mkdir()
        created = self.op("chart-export", studio.example("chart-export"))["result"][
            "file"
        ]
        with self.p.transaction():
            grant = files.pick_directory(self.p, folder)
            req = files.proposal(self.p, "file-copy", grant, created)
        with self.p.transaction():
            out = decide(self.p, req["id"], req["digest"], True)
        self.assertEqual(out["state"], "completed")
        self.assertEqual(
            (folder / created).read_bytes(),
            (self.p.directory / "exports" / created).read_bytes(),
        )
        with self.assertRaises(ValueError):
            files.directory(self.p, "selected:" + str(self.p.directory))
        (self.p.directory / "exports" / created).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            command(self.p, "Son çıktıyı masaüstüne kaydet")

    def test_approved_backup_without_snapshot_and_recovery(self):
        r = self.op("backup-export", {"name": "snapshot"})
        self.assertIn("Yedek bulunamadı", r["error"])
        self.op(
            "memory-save",
            dict(name="goal", category="objective", days=0, text="Local repair"),
        )
        data = self.op("backup-create-export", {"name": "snapshot"})["result"]
        self.assertTrue((self.p.directory / "exports" / data["file"]).exists())
        r = self.op(
            "restore",
            dict(
                name="recovered", source="snapshot", sha256=data["snapshot"]["sha256"]
            ),
        )
        self.assertEqual(r["state"], "completed")
        other = Profile(self.p.directory / "profiles" / "recovered")
        try:
            self.assertEqual(other.get("memory", "goal")["text"], "Local repair")
        finally:
            other.db.close()

    def test_calendar_relative_weekly_and_missed(self):
        from raya import calendar_rules, scheduler
        from datetime import datetime

        n = datetime(2026, 11, 28, 12, 0)
        for text, delay in [
            ("1 dakika sonra hatırlat.", 60),
            ("Notify me in 30 seconds", 30),
            ("Yarın sabah saat 9'da hatırlat.", 21 * 3600),
        ]:
            self.assertEqual(
                calendar_rules.parse(text, n)["at"] - int(n.timestamp()), delay
            )
        rule = calendar_rules.parse("Her pazartesi saat 10'da hatırlat.", n)
        self.op("schedule", rule)
        self.assertEqual(len(scheduler.tick(self.p, rule["at"] + 9 * 86400)), 1)
        t = self.p.get("schedules", rule["name"])["at"]
        self.assertEqual(datetime.fromtimestamp(t).weekday(), 0)
        self.assertGreater(t, rule["at"] + 9 * 86400)

    def test_chart_formats_and_motifs(self):
        from raya import charts, film

        for kind in ("bar", "line", "pie", "scatter"):
            cfg = dict(charts.EXAMPLE, kind=kind, format="pdf", name=kind)
            if kind == "scatter":
                cfg["values"] = [[1, 3], [2, 4], [3, 5]]
            self.assertEqual(self.op("chart-export", cfg)["state"], "completed")
            self.assertTrue(
                (self.p.directory / "exports" / (kind + ".pdf"))
                .read_bytes()
                .startswith(b"%PDF")
            )
        for subject in ("teleskop", "deniz feneri", "sis"):
            p = film.parse("6 saniyelik " + subject + " filmi oluştur")
            film.validate_args("project-render", p)
            self.assertEqual(p["language"], "tr")
            self.assertEqual(p["motif"], subject)
            self.assertNotIn("audio", p)

    def test_backoff_and_rollback_verification(self):
        seen = 0
        original = self.p.put

        def corrupt(kind, key, val):
            nonlocal seen
            if kind == "evolution" and key == "catalog":
                seen += 1
                val = {"corrupt": []}
            return original(kind, key, val)

        with patch.object(self.p, "put", side_effect=corrupt):
            self.assertEqual(
                evolution.repair(self.p, lambda: None)["state"], "rolled_back"
            )
        self.assertIsNone(self.p.get("evolution", "catalog"))
        with self.assertRaises(ValueError):
            evolution.repair(self.p, lambda: None)
        self.assertEqual(seen, 1)

    def test_stale_autonomy_and_install_gate(self):
        self.op("evolution-config", {"level": 2, "repair_catalog": True})
        with self.p.transaction():
            studio.halt(self.p)
        evolution.tick(self.p)
        self.assertIsNone(self.p.get("evolution", "catalog"))
        with self.assertRaises(ValueError):
            studio.plan(self.p, "install-ocr-tur", dict(url="http://invalid"))
        self.assertEqual(
            self.op("engineering-repair", {"target": "absent"})["state"], "failed"
        )

    def test_observational_worker_recovery_is_single_use(self):
        import time

        with self.p.transaction():
            req = studio.plan(self.p, "ocr-check", {})
            row = self.p.get("requests", req["id"])
            row["state"] = "in_progress"
            self.p.put("requests", req["id"], row)
            self.p.put(
                "worker_leases",
                req["id"],
                dict(
                    pid=999999, started=1, beat=time.time() - 120, operation="ocr-check"
                ),
            )
        with patch("raya.worker_health.status", return_value="exited"):
            r = self.op("worker-recover", dict(request=req["id"]))
            self.assertEqual(r["result"]["approval"]["state"], "pending")
            self.assertEqual(
                self.op("worker-recover", dict(request=req["id"]))["state"], "failed"
            )
        self.assertEqual(self.p.get("requests", req["id"])["state"], "failed")

    def test_versioned_correction_and_repeated_workflow(self):
        c = dict(name="language", revision=0, text="Türkçe")
        self.assertEqual(self.op("correction-save", c)["state"], "completed")
        self.assertEqual(self.op("correction-save", c)["state"], "failed")
        self.op("correction-save", dict(c, revision=1, text="English"))
        self.op("correction-undo", dict(name="language", revision=2))
        self.assertEqual(self.p.get("corrections", "language")["revisions"], ["Türkçe"])
        self.op("correction-delete", dict(name="language", revision=3))
        for _ in range(3):
            self.op("evolution-health", {})
        from raya import methods

        pair = "evolution-health/evolution-health"
        self.assertEqual(methods.suggestions(self.p)[pair], 2)
        with self.p.transaction():
            req = methods.propose(self.p, pair)
        self.assertEqual(req["state"], "pending")
        self.assertEqual(req["content"]["steps"][1]["after"], [0])

    def test_memory_selected_for_conversation_is_bounded(self):
        from raya import context

        self.op(
            "memory-save",
            dict(name="language", text="Türkçe yanıt", days=0, category="preference"),
        )
        self.op(
            "memory-save",
            dict(
                name="private-project",
                text="Other unselected fact",
                days=0,
                category="objective",
            ),
        )
        with patch.object(
            context, "prepare", return_value={"state": "pending"}
        ) as routed:
            with self.p.transaction():
                command(self.p, "Hafızamla sor: Türkçe | Hangi dil?")
        prompt = routed.call_args.args[1]
        self.assertIn("Türkçe yanıt", prompt)
        self.assertNotIn("Other unselected", prompt)
        with self.assertRaises(ValueError):
            with self.p.transaction():
                command(self.p, "Hafızamla sor: Türkçe | Hangi dil?")

    def test_omniroute_quota_scope_never_proves_cost(self):
        from raya import engine, cloud

        with self.p.transaction():
            engine.configure(
                self.p,
                dict(
                    offline=False,
                    routes={
                        "omni": {
                            "provider": "omniroute",
                            "model": "fixed",
                            "upstream": "gemini",
                            "account": "test",
                        }
                    },
                ),
            )
        row = dict(provider="gemini", accountId="test", allowed=True)
        with patch.object(cloud, "get_json", return_value=(row, {})):
            result = self.op("omni-account-check", {"route": "omni"})
        self.assertTrue(result["result"]["issuance_allowed"])
        self.assertEqual(
            cloud.classification(
                self.p, "omni", engine.config(self.p)["routes"]["omni"]
            ),
            "unknown",
        )
        with self.assertRaises(ValueError):
            engine.prepare(self.p, dict(route="omni", prompt="ping"))
        self.assertFalse(self.p.all("cloud_reservations"))

    def test_png_disclosure_bound_to_exact_import(self):
        from PIL import Image
        from raya import intelligence, files
        import hashlib

        path = files.directory(self.p, "imports") / "sample.png"
        Image.new("RGB", (16, 16), "orange").save(path)
        ref = {
            "file": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        self.assertTrue(
            intelligence.image_content(self.p, ref)["image_url"]["url"].startswith(
                "data:image/jpeg;base64,"
            )
        )
        Image.new("RGB", (16, 16), "green").save(path)
        with self.assertRaises(ValueError):
            intelligence.image_content(self.p, ref)

    def test_release_and_research_denials(self):
        with self.assertRaises(ValueError):
            studio.plan(self.p, "official-doc", dict(topic="http://localhost"))
        self.assertEqual(
            self.op("official-doc", dict(topic="openai"))["state"], "failed"
        )
        self.assertEqual(
            self.op("update-stage", dict(base="a" * 40, commit="b" * 40))["state"],
            "failed",
        )
        self.assertIsNone(self.p.get("release_preview", "active"))

    def test_scheduled_backup_review_coalesces_without_export(self):
        from raya import scheduler

        args = dict(
            studio.example("schedule"),
            kind="backup-review",
            name="backup-review",
            at=100,
            interval=86400,
        )
        self.assertEqual(self.op("schedule", args)["state"], "completed")
        scheduler.tick(self.p, 100)
        key = self.p.get("schedules", "backup-review")["last_request"]
        scheduler.tick(self.p, 172900)
        self.assertEqual(self.p.get("schedules", "backup-review")["last_request"], key)
        self.assertFalse(list((self.p.directory / "exports").glob("*.txt")))
        r = self.p.get("requests", key)
        self.assertEqual(r["state"], "pending")
        with self.p.transaction():
            self.assertEqual(
                decide(self.p, key, r["digest"], True)["state"], "completed"
            )
        scheduler.tick(self.p, 259300)
        self.assertNotEqual(
            self.p.get("schedules", "backup-review")["last_request"], key
        )

    def test_revoked_release_and_live_pool_refuse_before_io(self):
        from raya import cloud

        self.op("evolution-config", dict(level=4, repair_catalog=False))
        with self.p.transaction():
            studio.halt(self.p)
        with patch("raya.development.git", side_effect=AssertionError):
            self.assertEqual(
                self.op("update-stage", dict(base="a" * 40, commit="a" * 40))["state"],
                "failed",
            )
        with patch.object(cloud, "google_unbilled", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                cloud.reserve(
                    self.p, "stale", {"provider": "gemini"}, {}, 100, "stale", live=True
                )
        self.assertFalse(self.p.all("cloud_reservations"))

    def test_independent_live_task_review_reports_actual_result(self):
        import queue, threading
        from raya.reactor.operator import review_local

        receipts = {}
        r = live_session.local_tool(
            self.p,
            receipts,
            "request_local_task",
            {"kind": "chart", "values": [7, 12, 3]},
        )
        token = r["request"]
        original = self.p.get("requests", token)
        out = queue.Queue(1)
        for fingerprint, state in [
            ("invalid", "pending"),
            (original["digest"], "completed"),
        ]:
            t = threading.Thread(
                target=review_local,
                args=(
                    self.p.directory,
                    token,
                    fingerprint,
                    True,
                    out,
                    threading.Event(),
                ),
            )
            t.start()
            t.join(5)
            self.assertFalse(t.is_alive())
            kind, (key, result) = out.get_nowait()
            self.assertEqual((kind, key), ("local-result", token))
            current = live_session.local_tool(
                self.p, receipts, "task_status", {"id": token}
            )
            self.assertEqual(current["state"], state)
        self.assertTrue((self.p.directory / "exports" / current["file"]).is_file())

    def test_live_conversation_context_is_opt_in_bounded_and_profile_local(self):
        from raya import engine

        self.op("conversation-select", {"name": "voice"})
        with self.p.transaction():
            engine.configure(
                self.p,
                dict(routes={"native": dict(provider="gemini", model="native-audio")}),
            )
            self.p.put(
                "threads",
                "voice",
                [dict(user=str(i), assistant="Tamam") for i in range(5)],
            )
            ordinary = live_session.proposal(self.p, "native")
            shared = command(self.p, "canlı ses native 5 Aoede bağlamlı")
        self.assertNotIn("conversation", ordinary["content"])
        ctx = shared["content"]["conversation"]
        self.assertEqual([r["user"] for r in ctx["turns"]], ["2", "3", "4"])
        live_session.save_turn(
            self.p, "voice", dict(user="merhaba", assistant="Merhaba!"), "session"
        )
        self.assertEqual(self.p.get("threads", "voice")[-1]["source"], "gemini-live")
        self.op("conversation-select", {"name": "another"})
        live_session.save_turn(
            self.p, "voice", dict(user="other", assistant="ignored"), "session"
        )
        self.assertEqual(len(self.p.get("threads", "voice")), 6)
        self.assertEqual(self.p.get("threads", "another"), [])

    def test_reviewed_spoken_preference_and_storyboard(self):
        receipts = {}
        for kind, value in [
            ("remember", "Tercih ettiğim dil Türkçe"),
            ("storyboard", "18 saniyelik teleskop filmi oluştur"),
        ]:
            r = live_session.local_tool(
                self.p, receipts, "request_local_task", dict(kind=kind, text=value)
            )
            args = self.p.get("requests", r["request"])
            self.assertEqual(args["state"], "pending")
            with self.p.transaction():
                out = decide(self.p, r["request"], args["digest"], True)
            self.assertEqual(out["state"], "completed", out.get("error"))
        with self.assertRaises(ValueError):
            live_session.local_tool(
                self.p,
                receipts,
                "request_local_task",
                dict(kind="remember", text="x", approve=True),
            )
        self.assertTrue(self.p.all("memory"))
