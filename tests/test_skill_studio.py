import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
import wave

from raya.core import Profile
from raya import skill_lab as lab, skill_media as media, skill_panel as ui, autonomous


class StudioTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.p = Profile(self.path / "profile")
        self.addCleanup(self.p.db.close)

    def call(self, key, data=None, **kw):
        return ui.run(self.p, key, data if data is not None else ui.EXAMPLES[key][1],
                      threading.Event(), lambda _: None, **kw)

    def test_sources(self):
        self.assertEqual(set(lab.catalog()), set(ui.EXAMPLES))
        self.assertEqual(len(lab.catalog()), 12)
        for k, row in lab.catalog().items():
            self.assertIn("Permission is hereby granted", lab.guide(k))
            content = row["guide"].encode()
            self.assertEqual(hashlib.sha1(b"blob %d\0" % len(content)+content).hexdigest(), row["blob"])
            self.assertEqual(len(row["revision"]), 40)
        with self.assertRaises(ValueError):
            lab.ask(self.p,"qa","test")

    def test_counterexample_and_memory(self):
        self.assertEqual(self.call("quality")["status"],"PARTIAL")
        for x in (-1, 101):
            self.assertEqual(self.call("quality",{"target":"percent","cases":[
                dict(input=x,before=x,after=x)]})["status"],"FAIL")
        data = dict(project="RAYA-Core",branch="main",note="Sınır değerlerini test et")
        self.call("memory",data)
        other = Profile(self.p.directory)
        try:
            self.assertEqual(lab.note(other,dict(data,note=""))["notes"],[data["note"]])
            self.assertFalse(lab.note(other,dict(data,branch="dev",note=""))["notes"])
        finally:
            other.db.close()
        lab.remember_verified(self.p,dict(id="abc",target="percent",base="rev",attempts=[],
                                        candidate_digest="v", verification=dict(failed=0,total=14)))
        self.assertIn("percent",self.call("memory")["verified_history_by_revision"])

    def test_stop_and_bounds(self):
        with self.assertRaises(ValueError):
            self.call("improve")
        autonomous.control(self.p,"start",1,["weather"])
        with patch.object(autonomous, "head") as head:
            autonomous.cycle(self.p, deadline=0)
            head.assert_not_called()
        with patch.object(autonomous,"cycle",return_value={"state":"idle"}) as cycle:
            self.assertEqual(self.call("improve")["results"],[{"state":"idle"}])
            self.assertEqual(cycle.call_count,1)
        self.assertTrue(any(x["kind"]=="definition" and x["file"]=="reactor/weather.py"
                            for x in self.call("map")["matches"]))

    def test_routing_and_ab(self):
        tests = [{"task":word.split("|")[0], "expected":[key]} for key,word in lab.WORDS.items()]
        tests += [{"task":f"dosya listesi {i}", "expected":[]} for i in range(10)]
        self.assertEqual(self.call("check",tests)["correct"],len(tests))
        self.assertEqual(self.call("eval")["gained"],["test-1"])
        self.assertEqual(lab.evaluate([dict(id="a",expected=1,without=1,**{"with":True})])["lost"],["a"])

    def test_regression(self):
        self.assertEqual(self.call("delta")["new"],["a"])
        result = lab.delta("a ... FAIL\nb ... ok\nc ... ok\nRan 3 tests",
                           "a ... FAIL\nb ... ERROR\nc ... skipped 'os'\nRan 3 tests")
        self.assertEqual(result["existing"],["a"])
        self.assertEqual(result["new"],["b"])
        self.assertEqual(result["skipped"],["c"])
        self.assertEqual(lab.delta({}, {})["status"],"INCOMPLETE")
        with self.assertRaises(ValueError):
            lab.delta("a ... ok\nRan 2 tests",{})

    def test_web(self):
        for key in ("web","design"):
            path = self.path/(key+".html")
            self.call(key,dict(ui.SITE,title="<script>"),dest=path)
            page = path.read_text(encoding="utf-8")
            self.assertNotIn("<script>",page)
            self.assertEqual(self.call("qa",page)["static"],"PASS")
            with self.assertRaises(ValueError):
                self.call(key,dest=path)
        self.assertEqual(len(set(media.designs(ui.SITE).values())),3)
        self.assertEqual(self.call("qa",'<a href="#missing">a</a>')["static"],"FAIL")

    def test_video_and_narration(self):
        import av
        wav = self.path/"voice.wav"
        with wave.open(str(wav),"wb") as f:
            f.setparams((1,2,16000,0,"NONE",""))
            f.writeframes(b"\0\0"*16000)
        for key, voice in (("video",None),("voice",wav)):
            path = self.path/(key+".mp4")
            out = self.call(key,dict(size=[320,480],scenes=["İstanbul","Güneş"], seconds=1),
                            dest=path,wav=voice)
            self.assertEqual(out["frames"],30)
            with av.open(str(path)) as movie:
                self.assertEqual(len(movie.streams.audio), int(bool(voice)))
                self.assertEqual(sum(1 for _ in movie.decode(video=0)),30)

    def test_panel(self):
        import tkinter as tk
        from types import SimpleNamespace
        root = tk.Tk()
        try:
            root.withdraw()
            panel = ui.open_lab(SimpleNamespace(profile=self.p), root)
            panel.update_idletasks()
            self.assertTrue(panel.winfo_exists())
        finally:
            root.destroy()
