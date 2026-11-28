import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from raya import studio
from raya.core import Profile,decide
from raya.reactor.services import command

class Ultimate(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.p=Profile(self.home/"profile");self.addCleanup(self.p.db.close)

    def act(self,r):
        with self.p.transaction(): result=decide(self.p,r["id"],r["digest"],True)
        self.assertEqual(result["state"],"completed",result)
        return result["result"]

    def op(self,op,args):
        with self.p.transaction():r=studio.plan(self.p,op,args)
        return self.act(r)

    def test_turkish_requests(self):
        for text,op in (("Grafik çiz: 7, 12, 3","workspace"),("Yarın saat 10:15 hatırlat: Faturalar","schedule")):
            with self.p.transaction():r=command(self.p,text)
            self.assertEqual(r["destination"],op);self.act(r)
        with self.assertRaises(ValueError):studio.validate_workspace(dict(name="bad",components=[dict(kind="action",label="bad",value="exec")]))

    def test_transfer_requires_exact_file(self):
        from raya import files
        folder=self.home/"Desktop";folder.mkdir()
        src=folder/"test.txt";src.write_text("hello")
        with patch.object(Path,"home",return_value=self.home):
            with self.p.transaction():r=files.proposal(self.p,"file-import","desktop",src.name)
            src.write_text("changed")
            with self.p.transaction():self.assertEqual(decide(self.p,r["id"],r["digest"],True)["state"],"failed")
            with self.p.transaction():r=files.proposal(self.p,"file-import","desktop",src.name)
            self.act(r)
            self.assertEqual((self.p.directory/"imports"/src.name).read_text(),"changed")
            with self.assertRaises(ValueError):files.filename("../test.txt")
