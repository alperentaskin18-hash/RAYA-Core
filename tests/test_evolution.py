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
