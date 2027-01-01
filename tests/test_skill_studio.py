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
            lab.question(self.p,"qa","password=PRIVATE")

    def test_advice(self):
        stop = threading.Event()
        for key in ui.EXAMPLES:
            prompt = lab.question(self.p,key,"Erişilebilirliği nasıl ölçerim?")
            self.assertLess(len(prompt),2600)
            self.assertIn(lab.catalog()[key]["name"],prompt)
        with patch.object(lab.code,"local_model",return_value="qwen2.5-coder:1.5b") as choose, \
             patch.object(lab.code,"generate",return_value=("Örnek görüş", 128)) as generate:
            self.assertEqual(lab.consult(self.p,prompt,stop)["tokens"],128)
            stop.set()
            with self.assertRaises(ValueError):
                lab.consult(self.p,prompt,stop)
            generate.assert_called_once_with("qwen2.5-coder:1.5b",prompt,90,2)
            choose.assert_called_once()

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

    def test_desktop_entry(self):
        import os
        import runpy
        import tkinter as tk
        from types import SimpleNamespace
        from raya.reactor import live_ui
        entry = runpy.run_path(str(Path(__file__).resolve().parents[1]/"RAYA_Studio.pyw"))
        self.assertIsInstance(entry["missing"](),list)
        root = tk.Tk()
        root.withdraw()
        def drive():
            root.update_idletasks()
            panels = [w for w in root.winfo_children() if isinstance(w,tk.Toplevel)]
            self.assertEqual(len(panels),1)
            def descendants(w):
                for child in w.winfo_children():
                    yield child
                    yield from descendants(child)
            widgets = list(descendants(panels[0]))
            menu = next(w for w in widgets if isinstance(w,tk.Listbox))
            self.assertEqual(menu.size(),12)
            for n in range(12):
                menu.selection_clear(0,"end")
                menu.selection_set(n)
                menu.event_generate("<<ListboxSelect>>")
                root.update_idletasks()
        errors = []
        root.report_callback_exception = lambda *args:errors.append(str(args[1]))
        try:
            def create(p,profile_name):
                return SimpleNamespace(root=root,profile=p,run=drive,next_profile=None)
            with patch.dict(os.environ,{"RAYA_PROFILE":str(self.path/"entry")}), \
                 patch.object(live_ui,"LiveApp",side_effect=create):
                entry["launch"]()
                self.assertEqual(errors,[])
        finally:
            root.destroy()

    def test_ollama_comparison(self):
        data = {"ollama":[{"id":"a","task":"Sınır değerini belirle","expected":7331,"skill":"quality"}]}
        with patch.object(lab.code,"local_model",return_value="qwen2.5-coder:1.5b") as choose, \
             patch.object(lab.code,"generate",side_effect=[("0",25),("7331",240)]) as gen:
            receipt = self.call("eval",data)
            choose.assert_called_once()
            self.assertEqual(receipt["scores"]["gained"],["a"])
            self.assertEqual(receipt["cases"][0]["with_tokens"],240)
            prompts = [c.args[1] for c in gen.call_args_list]
            self.assertNotIn("7331"," ".join(prompts))
            self.assertLess(len(prompts[0]),len(prompts[1]))
            self.assertTrue(all(data["ollama"][0]["task"] in p for p in prompts))

    def test_mobile_and_wide(self):
        import os
        import shutil
        if os.name != "nt" and not shutil.which("google-chrome"):
            self.skipTest("No system Chrome")
        page = media.designs(ui.SITE)["deniz"]
        self.assertFalse(any(r["overflow"] for r in media.audit(page,True)["browser"]))
        broken = page.replace("</body>",'<button disabled>Gönder</button><div style="width:2200px;height:48px">Geniş öğe</div></body>')
        scans = media.audit(broken,True)["browser"]
        self.assertEqual(scans,media.audit(broken,True)["browser"])
        self.assertEqual([r["width"] for r in scans],[390,1280])
        for scan in scans:
            self.assertEqual(scan["review_buttons"],1,scan)
            self.assertGreaterEqual(scan["outside_viewport"],1,scan)
            self.assertTrue(scan["overflow"],scan)

    def test_full_hd_short(self):
        import av
        path = self.path/"short.mp4"
        report = self.call("video",dict(ui.SCENES,size=[1080,1920]),dest=path)
        self.assertEqual(report["frames"],240)
        with av.open(str(path)) as movie:
            v = movie.streams.video[0]
            self.assertEqual((v.width,v.height,v.average_rate),(1080,1920,30))
            self.assertEqual(v.time_base*v.duration,8)
            self.assertEqual(sum(1 for _ in movie.decode(video=0)),240)
