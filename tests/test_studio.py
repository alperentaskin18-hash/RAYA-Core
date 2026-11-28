import tempfile
import unittest
from raya import studio
from raya.core import Profile, decide


class Studio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Profile(tmp.name)
        self.addCleanup(self.p.db.close)

    def proposal(self, op, args):
        with self.p.transaction():
            return studio.plan(self.p, op, args)

    def accept(self, req):
        with self.p.transaction():
            return decide(self.p, req["id"], req["digest"], True)

    def run_op(self, op, args):
        result = self.accept(self.proposal(op, args))
        self.assertEqual(result["state"], "completed", result)
        return result["result"]

    def test_declarative(self):
        spec = studio.CATALOG["workspace"][2]
        self.run_op("workspace", spec)
        self.assertEqual(self.p.get("workspaces", "project"), spec)
        with self.assertRaises(ValueError):
            self.proposal(
                "workspace",
                dict(spec, components=[dict(kind="python", label="run", value="1")]),
            )
        req = self.proposal("workspace", spec)
        with self.p.transaction():
            studio.halt(self.p)
        self.assertEqual(self.accept(req)["state"], "denied")

    def test_computer_scopes(self):
        r = self.proposal("ocr", {"monitor": 1, "box": [0, 0, 40, 40]})
        self.assertIn("screen.read", r["permissions"])
        with self.assertRaises(ValueError):
            self.proposal("input", {"action": "shell"})
        with self.assertRaises(ValueError):
            self.proposal("screen", {"monitor": 1, "box": [0, 0, 5000, 5000]})

    def test_camera_consent(self):
        spec = studio.CATALOG["camera"][2]
        r = self.proposal("camera", spec)
        self.assertEqual(r["state"], "pending")
        with self.p.transaction():
            studio.cancel(self.p, r["id"])
        with self.assertRaises(ValueError):
            self.accept(r)
        with self.assertRaises(ValueError):
            self.proposal("camera", dict(spec, analysis=["upload"]))

    def test_gesture_mapping(self):
        cfg = studio.CATALOG["gesture"][2]
        self.proposal("gesture", cfg)
        with self.assertRaises(ValueError):
            self.proposal("gesture", dict(cfg, mapping={"point": "click"}))

    def test_agent_handoffs_and_budget(self):
        cfg = studio.CATALOG["agents"][2]
        result = self.run_op("agents", cfg)
        self.assertEqual(result["handoffs"]["review"]["data"]["verified"], ["brief"])
        self.assertEqual(
            self.accept(self.proposal("agents", dict(cfg, budget=32)))["state"],
            "failed",
        )
        with self.assertRaises(ValueError):
            self.proposal(
                "agents", dict(cfg, graph=[dict(id="a", role="verify", needs=["a"])])
            )

    def test_scheduler_recovery(self):
        from raya.scheduler import tick

        a = dict(studio.CATALOG["schedule"][2], at=100, interval=10)
        self.run_op("schedule", a)
        self.assertEqual(len(tick(self.p, 135)), 1)
        other = Profile(self.p.directory)
        try:
            self.assertFalse(tick(other, 139))
            self.assertEqual(len(tick(other, 140)), 1)
        finally:
            other.db.close()
        self.assertEqual(len(self.p.all("notifications")), 2)

    def test_flow_checkpoint_and_rollback(self):
        from raya.flows import control

        spec = studio.CATALOG["workspace"][2]
        a = {
            "name": "build",
            "scope": ["profile.write"],
            "steps": [{"operation": "workspace", "arguments": spec}],
        }
        self.assertEqual(control(self.p, "flow-dry-run", a)["effects"], 0)
        self.run_op("flow-create", a)

        def act(cmd):
            with self.p.transaction():
                return control(self.p, "flow-" + cmd, {"name": "build"})

        pending = act("next")["approval"]
        act("pause")
        self.assertEqual(self.p.get("requests", pending["id"])["state"], "cancelled")
        act("resume")
        r = act("next")["approval"]
        self.accept(r)
        self.assertEqual(act("status")["workflow"]["state"], "completed")
        self.run_op("flow-rollback", {"name": "build", "request": r["id"]})
        self.assertIsNone(self.p.get("workspaces", "project"))

    def test_character_keyframes(self):
        from raya.motion import stick_frame

        cfg = studio.CATALOG["stickman"][2]
        self.assertNotEqual(
            stick_frame(1, 0.2, cfg).tobytes(), stick_frame(2, 0.8, cfg).tobytes()
        )
        with self.assertRaises(ValueError):
            self.proposal("stickman", dict(cfg, keyframes=[[0, 1], [0, 0.1]]))

    def test_storyboard_timing(self):
        from raya.shorts import frame

        cfg = studio.CATALOG["shorts"][2]
        self.assertEqual(frame(16, 0.25, cfg).size, (540, 960))
        with self.assertRaises(ValueError):
            self.proposal("shorts", dict(cfg, seconds=4))

    def test_procedural_cinema(self):
        from raya.cinema import frame

        cfg = studio.CATALOG["cinema"][2]
        self.assertEqual(frame(1, 0.2, cfg).tobytes(), frame(1, 0.2, cfg).tobytes())
        self.assertNotEqual(frame(0, 0, cfg).tobytes(), frame(25, 0.8, cfg).tobytes())

    def test_profile_switch_isolates_workspace_and_reopens_original(self):
        from unittest.mock import patch
        from raya.studio_hud import run_profiles, profile_path

        self.run_op("workspace", studio.example("workspace"))
        visited = []
        base = self.p.directory

        class App:
            def __init__(self, p, profile_name):
                self.profile = p
                self.name = profile_name

            def run(self):
                visited.append((self.name, self.profile.get("workspaces", "project")))
                self.next_profile = ["operator", "default", None][len(visited) - 1]

        with patch("raya.reactor.live_ui.LiveApp", App):
            run_profiles(self.p)
        self.assertEqual(
            [row[0] for row in visited], ["default", "operator", "default"]
        )
        self.assertIsNone(visited[1][1])
        self.assertEqual(visited[0][1], visited[2][1])
        with self.assertRaises(ValueError):
            profile_path(base, "../outside")

    def test_embedded_workspace_navigation_and_provider_hover(self):
        from types import SimpleNamespace
        from raya.reactor.live_ui import LiveApp
        from raya.studio_hud import show_workspace

        app = LiveApp(self.p)
        try:
            app.root.update()
            show_workspace(app, studio.example("workspace"))
            app.root.update_idletasks()
            self.assertTrue(app.canvas.children["workspace"].winfo_ismapped())
            app.navigate("Ana Sayfa")
            self.assertNotIn("workspace", app.canvas.children)
            app.data["routes"] = {
                "second": {
                    "provider": "gemini",
                    "state": "Keşfi kontrol et",
                    "detail": "Rota ayrıntıları",
                }
            }
            app.provider_icon("gemini", 430)
            self.assertIn("badge-gemini", app.photos)
            x, y = app.xy(350, 430)
            app.provider_hover(SimpleNamespace(x=x, y=y))
            self.assertEqual(app.hover_detail, "Rota ayrıntıları")
        finally:
            app.close()

    def test_resource_edges_and_verified_goal_event(self):
        from raya.scheduler import tick

        spec = studio.example("schedule")
        self.run_op("schedule", dict(spec, name="pressure", kind="ram"))
        self.run_op("schedule", dict(spec, name="complete", kind="task-verified"))
        self.assertEqual(tick(self.p, 100, 10), [])
        self.assertEqual([r["rule"] for r in tick(self.p, 101, 90)], ["pressure"])
        self.assertEqual(tick(self.p, 102, 90), [])
        self.run_op("agents", studio.example("agents"))
        self.assertEqual([r["rule"] for r in tick(self.p, 103, 20)], ["complete"])
        self.assertEqual([r["rule"] for r in tick(self.p, 104, 90)], ["pressure"])

    def test_halt_interrupts_claimed_work_from_separate_profile(self):
        from unittest.mock import patch
        from threading import Event, Thread

        req = self.proposal("camera", studio.example("camera"))
        entered = Event()
        resume = Event()
        results = []

        def session(p, op, args, check, emit):
            entered.set()
            if not resume.wait(5):
                raise AssertionError("missing stop")
            check()
            raise AssertionError("effect continued after emergency stop")

        def worker():
            p = Profile(self.p.directory)
            try:
                with p.transaction():
                    results.append(decide(p, req["id"], req["digest"], True))
            finally:
                p.db.close()

        with patch("raya.camera.perform", session):
            thread = Thread(target=worker)
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                with self.p.transaction():
                    studio.halt(self.p)
            finally:
                resume.set()
                thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(results[0]["state"], "cancelled")

    def test_scoped_cancel_reconciles_running_flow(self):
        from raya.flows import control
        from threading import Event, Thread
        from unittest.mock import patch

        cfg = studio.example("camera")
        self.run_op(
            "flow-create",
            dict(
                name="capture",
                scope=studio.CATALOG["camera"][1],
                steps=[dict(operation="camera", arguments=cfg)],
            ),
        )

        def act(cmd):
            with self.p.transaction():
                return control(self.p, "flow-" + cmd, {"name": "capture"})

        req = act("next")["approval"]
        ready, release = Event(), Event()

        def capture(p, op, args, check, emit):
            ready.set()
            assert release.wait(5)
            check()

        def worker():
            p = Profile(self.p.directory)
            try:
                with p.transaction():
                    decide(p, req["id"], req["digest"], True)
            finally:
                p.db.close()

        with patch("raya.camera.perform", capture):
            thread = Thread(target=worker)
            thread.start()
            try:
                self.assertTrue(ready.wait(5))
                self.assertEqual(act("cancel")["workflow"]["state"], "stopping")
            finally:
                release.set()
                thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(act("status")["workflow"]["state"], "cancelled")
        self.assertEqual(self.p.get("requests", req["id"])["state"], "cancelled")
