import unittest
from dataclasses import replace
from pathlib import Path
from gamematch.agent import GameMatchAgent
from gamematch.config import get_settings
from gamematch.profile import extract_rules

class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(__file__).resolve().parents[1]/"data/games_steam.csv"
        cls.agent=GameMatchAgent(settings=replace(get_settings(),force_offline=True,data_path=path,clarify_mode="auto"))

    def test_beginner(self):
        for text in ("несложное", "не очень сложное", "нетрудную"):
            self.assertEqual(extract_rules(text)["difficulty"],"easy")
        self.agent.chat("beginner","Я новичок, хочу что-нибудь спокойное")
        answer=self.agent.chat("beginner","На ПК, несложное, для одного")
        self.assertEqual(len(answer.results),5)
        for g in answer.results:
            self.assertEqual(g["difficulty"],"easy")
            self.assertIn("PC",g["platforms"])

    def test_expert(self):
        answer=self.agent.chat("expert","Хочу сложную тактическую RPG на ПК с пошаговыми боями")
        self.assertEqual(len(answer.results),5)
        self.assertTrue(all(g["difficulty"]=="hard" and "PC" in g["platforms"] for g in answer.results))

    def test_reference(self):
        answer=self.agent.chat("reference","Хочу атмосферное, как Hollow Knight, но короче")
        ref=self.agent.catalog.by_id["hollow-knight"]
        self.assertEqual(len(answer.results),5)
        self.assertTrue(all(g["id"]!=ref.id and g["hours"]<ref.hours for g in answer.results))

class NativeToolsTests(unittest.TestCase):
    def test_allowed_tool(self):
        from unittest.mock import patch
        from gamematch.llm import OllamaLLM
        from gamematch.planner import PLAN_SYSTEM
        import os
        model=OllamaLLM(replace(get_settings(),force_offline=True))
        model._available=True
        fn={"name":"search_games","arguments":{"platform":"PC","query_en":"puzzle"}}
        result={"done":True,"message":{"tool_calls":[{"function":fn}]}}
        with patch.dict(os.environ,{"GAMEMATCH_TOOLS":"1"}),patch.object(model,"request",return_value=result) as req:
            self.assertEqual(model.json(PLAN_SYSTEM,"{}")["intent"],"search")
            self.assertEqual(req.call_args.args[1]["tools"][0]["function"]["name"],"search_games")
            fn["name"]="unknown"
            self.assertIsNone(model.json(PLAN_SYSTEM,"{}"))
