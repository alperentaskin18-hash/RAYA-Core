import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from raya import ai_protocol as wire, cloud, engine
from raya.core import Profile


class Mega03(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.p=Profile(Path(folder.name))
        self.addCleanup(self.p.db.close)

    def test_gemini_length_requires_one_fresh_reservation(self):
        route=dict(provider="gemini",model="fixture")
        engine.configure(self.p,dict(routes={"g":route},offline=False,retries=0))
        reviewed=dict(route,alias="g",port=443,reservation=512)
        content=dict(routes=[reviewed],budget=4096,retries=0,zero_cost=True,gemini_continuations=1,
                     stream=False,schema=None,tools=[],tool_results=[],prompt="say hi",max_output_tokens=128)
        def exchange(p,token,route,turn,reply):
            first="continuation" not in turn
            reply.chat({"choices":[{"message":{"content":"Mer" if first else "haba"},"finish_reason":"length" if first else "stop"}]},False)
            return reply.result(turn)
        with patch.object(cloud,"reserve") as reserve,patch.object(engine,"exchange",side_effect=exchange):
            output=engine.execute(self.p,"fixture",content,self.p.settings())
        self.assertEqual((output["text"],output["attempts"],reserve.call_count),("Merhaba",2,2))
        with patch.object(cloud,"reserve",side_effect=[None,ValueError("quota")]),patch.object(engine,"exchange",side_effect=exchange):
            with self.assertRaisesRegex(ValueError,"kota"):
                engine.execute(self.p,"exhausted",content,self.p.settings())
        reply=wire.Reply(lambda _:None)
        reply.finish="length"
        with self.assertRaises(wire.IncompleteReply):
            reply.result(content)

    def test_catalog_refresh_respects_offline_age_and_lease(self):
        route=dict(provider="gemini",model="fixture")
        engine.configure(self.p,dict(routes={"g":route},offline=False))
        old={"time":1,"state":"ready","route":cloud.binding(route),"models":[]}
        self.p.put("cloud_catalog","g",old)
        def discover(p,alias):
            self.assertEqual(cloud.discover(p,alias)["state"],"refreshing")
            current=dict(old,time=1001)
            p.put("cloud_catalog",alias,current)
            return current
        with patch.object(cloud.time,"time",return_value=1001),patch.object(cloud,"_discover_result",side_effect=discover) as read:
            cloud.discover(self.p,"g",automatic=True)
            cloud.discover(self.p,"g",automatic=True)
            read.assert_called_once()
            engine.configure(self.p,{"offline":True})
            self.p.put("cloud_catalog","g",old)
            cloud.discover(self.p,"g",automatic=True)
            read.assert_called_once()
