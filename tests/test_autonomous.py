"""Synthetic proposals never count as model acceptance."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from raya import autonomous as auto, development as dev, evolution_code as code, studio
from raya.core import Profile


class Autonomy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Profile(Path(tmp.name) / "profile")
        self.addCleanup(self.p.db.close)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        dev.git(self.repo, "init")
        (self.repo / "development_targets").mkdir()
        self.file = self.repo / code.TARGETS["percent"][0]
        self.file.write_bytes(b"def solve(percent):\n    return 0\n")
        dev.git(self.repo, "add", ".")
        dev.git(self.repo, "commit", "-m", "fixture")
        self.base = auto.head(self.repo)
        for target, result in [
            ("resources", dict(cpu_percent=1, available_mb=3000, disk_free_mb=10000)),
            ("code.local_model", "fixture"), ("dev.sandbox", ([7], 0)),
        ]:
            mock = patch("raya.autonomous." + target, return_value=result)
            mock.start()
            self.addCleanup(mock.stop)

    def run_job(self, level=3, **limits):
        auto.control(self.p, "start", level, ["percent"], **limits)
        return auto.cycle(self.p, self.repo)

    def test_idle_and_schedule(self):
        auto.control(self.p, "start", 2)
        with patch.object(auto, "idle_seconds", return_value=1):
            self.assertEqual(auto.tick(self.p)["state"], "waiting_for_idle")
        with patch.object(auto, "idle_seconds", return_value=500), patch.object(
            auto, "cycle", return_value={"state": "idle"}
        ) as cycle, patch("psutil.Process"):
            auto.tick(self.p)
            auto.tick(self.p)
            cycle.assert_called_once()
        self.assertGreater(auto.config(self.p)["due"], auto.now())
        auto.control(self.p, "pause")
        self.assertEqual(auto.tick(self.p)["state"], "paused")

    def test_fenced_predicate(self):
        original = 'def condition(code):\n    if code in (1, 2):\n        return "Açık"\n'
        tests = dict(failed=1, examples=[dict(input=3, expected="Açık")])
        result = code.replacement("weather", original, tests, "example\n```python\nif code in (1, 2, 3):\n```")
        self.assertIn("(1, 2, 3)", result)

    def test_remote_admission_and_billing(self):
        from raya import evolution_remote as remote
        env = dict(GITHUB_ACTIONS="true", RUNNER_ENVIRONMENT="github-hosted", RUNNER_OS="Linux",
                   GITHUB_REPOSITORY=remote.REPOSITORY, GITHUB_EVENT_NAME="schedule", GITHUB_REF="refs/heads/main",
                   GITHUB_SHA=self.base, GITHUB_RUN_ID="1", GITHUB_RUN_ATTEMPT="1",
                   GOOGLE_READ="test", RAYA_PROJECT="123", GEMINI_KEY="fixture")
        info = dict(private=False, visibility="public", full_name=remote.REPOSITORY, default_branch="main")
        runs = dict(total_count=1, workflow_runs=[dict(id=1)])
        with patch.dict(remote.os.environ, env), patch.object(auto, "head", return_value=self.base):
            with patch.object(remote, "github", side_effect=[info, runs]):
                self.assertEqual(remote.gate(), "main")
            for metadata, quota in [(dict(info, private=True), runs), (info, dict(runs, total_count=7))]:
                with patch.object(remote, "github", side_effect=[metadata, quota]), self.assertRaises(ValueError):
                    remote.gate()
            with patch.object(remote.cloud, "google_unbilled", return_value={"unbilled": False}), patch.object(
                    remote, "api") as send, self.assertRaises(ValueError):
                remote.Gemini().generate("fixture", 10)
            send.assert_not_called()

    def test_guards(self):
        self.assertEqual(auto.cycle(self.p)["level"], 0)
        with self.assertRaises(ValueError):
            auto.control(self.p, "start", 2, ["lines"])
        with self.assertRaises(ValueError):
            auto.control(self.p, "start", 4, ["raya/studio.py"])
        with self.assertRaises(ValueError):
            auto.control(self.p, "start", 4, tokens=999999)
        auto.control(self.p, "start", 4)
        studio.halt(self.p)
        self.assertEqual(auto.cycle(self.p)["state"], "revoked")
        for bad in ("import os", "def solve(percent): return percent.__class__",
                    "def solve(percent): return open(percent)", "def solve(percent): return 'token'"):
            with self.assertRaises(ValueError):
                code.canonical("percent", bad)

    def test_lock_and_no_isolation(self):
        self.p.put("autonomy", "lease", dict(until=auto.now()+60))
        self.assertEqual(self.run_job()["state"], "busy")
        self.p.drop("autonomy", "lease")
        with patch.object(dev, "sandbox", side_effect=ValueError), patch.object(code, "generate") as inference:
            self.assertEqual(self.run_job()["phase"], "BLOCKED")
            inference.assert_not_called()

    @patch.object(code, "evaluate", return_value=dict(total=1, failed=1, examples=[]))
    def test_retry_budget_and_read_only(self, evaluate):
        with patch.object(code, "generate", return_value=("bad", 5)) as inference:
            self.assertEqual(self.run_job(1)["phase"], "analysis")
            inference.assert_not_called()
            result = self.run_job(tokens=8192)
            self.assertEqual((result["phase"], result["rounds"], result["tokens"]), ("failed", 2, 10))
            self.assertEqual(auto.cycle(self.p, self.repo)["state"], "idle")

    def simulate(self, level):
        failed = dict(total=1, failed=1, examples=[])
        passed = dict(total=1, failed=0, examples=[])
        with patch.object(code, "evaluate", side_effect=[failed, failed, passed, passed]), patch.object(
            code, "generate", return_value=("def solve(percent): return percent", 123)
        ):
            return self.run_job(level)

    def test_no_commit_at_two(self):
        job = self.simulate(2)
        self.assertEqual(job["phase"], "tested")
        self.assertNotIn("commit", job)

    def test_private_index_and_rollback(self):
        self.file.write_bytes(b"owner changes")
        dev.git(self.repo, "add", ".")
        staged = dev.git(self.repo, "write-tree")
        result = self.simulate(4)
        self.assertEqual(result["phase"], "proposed", result)
        self.assertEqual(result["tokens"], 246)
        self.assertEqual(auto.head(self.repo), self.base)
        self.assertEqual(dev.git(self.repo, "write-tree"), staged)
        self.assertEqual(self.file.read_bytes(), b"owner changes")
        self.assertEqual(dev.git(self.repo, "rev-parse", result["branch"]).decode().strip(), result["commit"])
        auto.rollback(self.p, result["id"], self.repo)
        self.assertNotIn(result["branch"].encode(), dev.git(self.repo, "branch"))

    def test_stop_mid_inference(self):
        def interrupt(*args):
            auto.control(self.p, "stop")
            return "unused", 5
        with patch.object(code, "evaluate", return_value=dict(total=1, failed=1, examples=[])), patch.object(
                code, "generate", side_effect=interrupt):
            self.assertEqual(self.run_job()["phase"], "deferred")
            self.assertEqual(auto.cycle(self.p)["state"], "stopped")
