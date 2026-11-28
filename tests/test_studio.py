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
