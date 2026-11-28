import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from raya import evolution, studio, voice, live_session
from raya.core import Profile,decide
from raya.reactor.services import command

class EvolutionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Profile(Path(tmp.name)/"profile")
        self.addCleanup(self.p.db.close)

    def op(self,op,args,allow=True):
        with self.p.transaction(): req=studio.plan(self.p,op,args)
        with self.p.transaction(): return decide(self.p,req["id"],req["digest"],allow)

    def test_default_observation_reversible_repair_and_retrieval(self):
        self.assertFalse(evolution.observe(self.p)["catalog_valid"])
        evolution.tick(self.p)
        self.assertIsNone(self.p.get("evolution","catalog"))
        self.assertEqual(self.op("evolution-config",dict(level=2,repair_catalog=True),False)["state"],"denied")
        self.assertEqual(self.op("evolution-repair",{})["result"]["previous_successes"],0)
        self.assertTrue(evolution.observe(self.p)["catalog_valid"])
        self.op("evolution-undo",{})
        self.assertEqual(self.op("evolution-repair",{})["result"]["previous_successes"],1)
        self.assertEqual(len(evolution.report(self.p)["recent"]),3)

    def test_dedup_and_safe_skill_basis(self):
        self.assertEqual(self.op("evolution-skill",{"name":"health"})["state"],"failed")
        self.op("evolution-skill",{"name":"health"})
        self.assertEqual(list(self.p.all("faults").values())[0]["count"],2)
        for _ in range(2):self.op("evolution-health",{})
        self.assertEqual(self.op("evolution-skill",{"name":"health"},False)["state"],"denied")
        self.assertEqual(self.op("evolution-skill",{"name":"health"})["state"],"completed")
        self.assertIn("rss",self.op("evolution-use",{"name":"health"})["result"])

    def test_live_voice_admission_before_devices(self):
        with patch("raya.voice_audio.audio_client",side_effect=AssertionError):
            with self.assertRaises(ValueError): live_session.proposal(self.p,"absent")
            r=self.op("gemini-live",dict(route="gemini",seconds=5,voice="Kore",binding="0"*64))
            self.assertEqual(r["state"],"failed")

    def test_input_gain_clipping_and_manual_gain(self):
        from array import array
        from raya.signal_audio import InputGain
        block=array("h",[200]*voice.FRAME).tobytes()
        gain=InputGain(dict(gain_db=12))
        pcm,m=gain.process(block)
        self.assertTrue(790<voice.analyze(pcm)[0]<802)
        self.assertEqual(m["clipped"],0)
        _,m=gain.process(array("h",[20000]*voice.FRAME).tobytes())
        self.assertEqual(m["clipped"],voice.FRAME)
