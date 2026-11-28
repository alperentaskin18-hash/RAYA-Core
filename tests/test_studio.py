import tempfile
import unittest
from raya import studio
from raya.core import Profile, decide


class Studio(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Profile(tmp.name)
        self.addCleanup(self.p.db.close)

    def proposal(self,op,args):
        with self.p.transaction():return studio.plan(self.p,op,args)

    def accept(self,req):
        with self.p.transaction():return decide(self.p,req["id"],req["digest"],True)

    def run_op(self,op,args):
        result=self.accept(self.proposal(op,args))
        self.assertEqual(result["state"],"completed",result)
        return result["result"]

    def test_declarative(self):
        spec=studio.CATALOG["workspace"][2]
        self.run_op("workspace",spec)
        self.assertEqual(self.p.get("workspaces","project"),spec)
        with self.assertRaises(ValueError):self.proposal("workspace",dict(spec,components=[dict(kind="python",label="run",value="1")]))
        req=self.proposal("workspace",spec)
        with self.p.transaction():studio.halt(self.p)
        self.assertEqual(self.accept(req)["state"],"denied")

    def test_computer_scopes(self):
        r=self.proposal("ocr",{"monitor":1,"box":[0,0,40,40]})
        self.assertIn("screen.read",r["permissions"])
        with self.assertRaises(ValueError):self.proposal("input",{"action":"shell"})
        with self.assertRaises(ValueError):self.proposal("screen",{"monitor":1,"box":[0,0,5000,5000]})

    def test_camera_consent(self):
        spec=studio.CATALOG["camera"][2]
        r=self.proposal("camera",spec)
        self.assertEqual(r["state"],"pending")
        with self.p.transaction():studio.cancel(self.p,r["id"])
        with self.assertRaises(ValueError):self.accept(r)
        with self.assertRaises(ValueError):self.proposal("camera",dict(spec,analysis=["upload"]))

    def test_gesture_mapping(self):
        cfg=studio.CATALOG["gesture"][2]
        self.proposal("gesture",cfg)
        with self.assertRaises(ValueError):self.proposal("gesture",dict(cfg,mapping={"point":"click"}))

    def test_agent_handoffs_and_budget(self):
        cfg=studio.CATALOG["agents"][2]
        result=self.run_op("agents",cfg)
        self.assertEqual(result["handoffs"]["review"]["data"]["verified"],["brief"])
        self.assertEqual(self.accept(self.proposal("agents",dict(cfg,budget=32)))["state"],"failed")
        with self.assertRaises(ValueError):self.proposal("agents",dict(cfg,graph=[dict(id="a",role="verify",needs=["a"])]))

    def test_scheduler_recovery(self):
        from raya.scheduler import tick
        a=dict(studio.CATALOG["schedule"][2],at=100,interval=10)
        self.run_op("schedule",a)
        self.assertEqual(len(tick(self.p,135)),1)
        other=Profile(self.p.directory)
        try:self.assertFalse(tick(other,139));self.assertEqual(len(tick(other,140)),1)
        finally:other.db.close()
        self.assertEqual(len(self.p.all("notifications")),2)

    def test_flow_checkpoint_and_rollback(self):
        from raya.flows import control
        spec=studio.CATALOG["workspace"][2]
        a={"name":"build","scope":["profile.write"],"steps":[{"operation":"workspace","arguments":spec}]}
        self.assertEqual(control(self.p,"flow-dry-run",a)["effects"],0)
        self.run_op("flow-create",a)
        def act(cmd):
            with self.p.transaction():return control(self.p,"flow-"+cmd,{"name":"build"})
        pending=act("next")["approval"];act("pause")
        self.assertEqual(self.p.get("requests",pending["id"])["state"],"cancelled")
        act("resume");r=act("next")["approval"];self.accept(r)
        self.assertEqual(act("status")["workflow"]["state"],"completed")
        self.run_op("flow-rollback",{"name":"build","request":r["id"]})
        self.assertIsNone(self.p.get("workspaces","project"))

    def test_character_keyframes(self):
        from raya.motion import stick_frame
        cfg=studio.CATALOG["stickman"][2]
        self.assertNotEqual(stick_frame(1,.2,cfg).tobytes(),stick_frame(2,.8,cfg).tobytes())
        with self.assertRaises(ValueError):self.proposal("stickman",dict(cfg,keyframes=[[0,1],[0,.1]]))

    def test_storyboard_timing(self):
        from raya.shorts import frame
        cfg=studio.CATALOG["shorts"][2]
        self.assertEqual(frame(16,.25,cfg).size,(540,960))
        with self.assertRaises(ValueError):self.proposal("shorts",dict(cfg,seconds=4))

    def test_procedural_cinema(self):
        from raya.cinema import frame
        cfg=studio.CATALOG["cinema"][2]
        self.assertEqual(frame(1,.2,cfg).tobytes(),frame(1,.2,cfg).tobytes())
        self.assertNotEqual(frame(0,0,cfg).tobytes(),frame(25,.8,cfg).tobytes())
