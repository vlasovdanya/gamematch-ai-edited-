import json
import unittest
from unittest.mock import patch
from dataclasses import replace
from types import SimpleNamespace
from gamematch.llm import OllamaLLM
from gamematch.config import get_settings
from gamematch.explain import guard, _quality_game_facts
from gamematch.data import load_games
from evaluation.local_eval import (summarize, reference, METRICS, classify_agent,
                                   validate_agent_calls, collect_safely)


class LocalTests(unittest.TestCase):
    def test_unreachable(self):
        with patch.object(OllamaLLM,'request',side_effect=ConnectionError("offline")):
            llm=OllamaLLM(replace(get_settings(),force_offline=False))
            self.assertFalse(llm.available)
            self.assertIsNone(llm.json('s','u'))

    def test_truncated(self):
        with patch.object(OllamaLLM,'request',side_effect=[{},dict(done=True,done_reason='length')]):
            llm=OllamaLLM(replace(get_settings(),force_offline=False))
            self.assertIsNone(llm.json('s','u'))

    def test_invalid_or_missing_scores(self):
        row=dict(scores={},all_llm=False,precision_at_5=0)
        self.assertIsNone(summarize([row],1)['ragas_mean'])
        row['scores']={k:float('nan') for k in METRICS}
        self.assertFalse(summarize([row],1)['ragas_complete'])
        row['scores']={k:0.25 for k in METRICS}
        self.assertFalse(summarize([row],2)['ragas_complete'])
        self.assertEqual(summarize([row],1)['full_llm'],0)

    def test_scenario_error_is_recorded_and_does_not_prevent_next_scenario(self):
        recorder = SimpleNamespace(calls=[{
            "agent": "planner", "meta": {"done": False}, "response": None,
            "error": "temporary timeout",
        }])
        first = {"id": "test-01", "query": "first query", "criteria": "PC"}
        second = {"id": "test-02", "query": "second query", "criteria": "PC"}
        success = {"id": "test-02", "all_llm": True, "scores": {}}
        with patch("evaluation.local_eval.collect",
                   side_effect=[RuntimeError("one scenario failed"), success]):
            failed_row = collect_safely(object(), first, recorder, {})
            next_row = collect_safely(object(), second, recorder, {})
        self.assertFalse(failed_row["all_llm"])
        self.assertIn("one scenario failed", failed_row["errors"]["agent_pipeline"])
        self.assertEqual(failed_row["id"], "test-01")
        self.assertTrue(next_row["all_llm"])
        self.assertEqual(next_row["id"], "test-02")

    def test_alias_guard(self):
        game=load_games(get_settings().data_path)[0]
        names={'путешествие':'journey'}
        self.assertTrue(guard('Космическое путешествие в стиле ретро.',game,'',names,set()))
        self.assertFalse(guard('В игре «Путешествие» можно гулять.',game,'',names,set()))

    def test_ground_truth(self):
        text=reference({'criteria':'PC;coop;!horror;h12;free;~Portal 2'})
        for value in ['PC','кооператив','horror','12','Бесплатная','Portal 2']:
            self.assertIn(value,text)

    def test_classifies_each_specialist_by_system_prompt(self):
        prompts = {
            "planner": "Ты — модуль понимания запросов поисковой системы",
            "retrieval": "Ты — Retrieval Agent Михаила",
            "ranking": "Ты — Ranking Agent Данила",
            "quality": "Ты консультант по видеоиграм и Quality Agent Ангелины",
        }
        for role, prompt in prompts.items():
            with self.subTest(role=role):
                self.assertEqual(classify_agent(prompt), role)
        self.assertEqual(classify_agent("unknown prompt"), "unknown")

    def test_quality_facts_are_localized_before_llm_call(self):
        game = SimpleNamespace(
            id="sample-game",
            genres=["Dark Fantasy", "4X"],
            tags=["Action", "Fantasy"],
        )
        facts = _quality_game_facts(game)
        self.assertEqual(facts, {
            "id": "sample-game",
            "genres": ["тёмное фэнтези", "глобальная стратегия"],
            "tags": ["экшен", "фэнтези"],
        })
        for value in facts["genres"] + facts["tags"]:
            self.assertNotRegex(value, r"[A-Za-z]")

    def test_four_agent_validation_rejects_missing_or_invalid_calls(self):
        calls = [
            {"agent": "planner", "meta": {"done": True}, "response": {"intent": "search"}, "error": ""},
            {"agent": "retrieval", "meta": {"done": True}, "response": {"queries": ["cozy exploration game"]}, "error": ""},
            {"agent": "ranking", "meta": {"done": True}, "response": {"ordered_ids": ["one", "two"]}, "error": ""},
            {"agent": "quality", "meta": {"done": True}, "response": {"explanations": {"one": "Подходит по игровым особенностям."}}, "error": ""},
        ]
        sources = {role: "llm" for role in ("planner", "retrieval", "ranking", "quality")}
        self.assertTrue(all(validate_agent_calls(calls, sources, 1).values()))

        missing = [call for call in calls if call["agent"] != "retrieval"]
        self.assertFalse(validate_agent_calls(missing, sources, 1)["retrieval"])

        invalid = [dict(call) for call in calls]
        invalid[2] = {**invalid[2], "response": {"ordered_ids": ["one", "one"]}}
        self.assertFalse(validate_agent_calls(invalid, sources, 1)["ranking"])

    def test_four_agent_validation_rejects_fallback_sources(self):
        calls = [
            {"agent": "planner", "meta": {"done": True}, "response": {"intent": "search"}, "error": ""},
            {"agent": "retrieval", "meta": {"done": True}, "response": {"queries": ["cozy exploration game"]}, "error": ""},
            {"agent": "ranking", "meta": {"done": True}, "response": {"ordered_ids": ["one", "two"]}, "error": ""},
            {"agent": "quality", "meta": {"done": True}, "response": {"explanations": {"one": "Подходит по игровым особенностям."}}, "error": ""},
        ]
        sources = {"planner": "llm", "retrieval": "vector", "ranking": "deterministic", "quality": "template"}
        status = validate_agent_calls(calls, sources, 1)
        self.assertFalse(status["retrieval"])
        self.assertFalse(status["ranking"])
        self.assertFalse(status["quality"])
