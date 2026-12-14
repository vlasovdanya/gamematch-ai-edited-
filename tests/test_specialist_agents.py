import json
import unittest

from gamematch.agent import GameMatchAgent
from gamematch.agents import (
    AgentCoordinator, PlannerAgent, QualityAgent, RankingAgent, RetrievalAgent,
)
from gamematch.catalog import Catalog
from gamematch.llm import NullLLM


class SpecialistAgentStructureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agent = GameMatchAgent(catalog=Catalog(), llm=NullLLM())

    def test_four_distinct_specialists_are_registered(self):
        agent = self.agent
        self.assertIsInstance(agent.planner_agent, PlannerAgent)
        self.assertIsInstance(agent.retrieval_agent, RetrievalAgent)
        self.assertIsInstance(agent.ranking_agent, RankingAgent)
        self.assertIsInstance(agent.quality_agent, QualityAgent)
        self.assertEqual(len({id(agent.planner_agent), id(agent.retrieval_agent),
                              id(agent.ranking_agent), id(agent.quality_agent)}), 4)

    def test_coordinator_routes_through_each_specialist(self):
        nodes = self.agent.coordinator.nodes()
        self.assertEqual(nodes["understand"], self.agent.planner_agent.run)
        self.assertEqual(nodes["retrieve"], self.agent.retrieval_agent.run)
        self.assertEqual(nodes["rank"], self.agent.ranking_agent.run)
        self.assertEqual(nodes["explain"], self.agent.quality_agent.run)
        self.assertEqual(AgentCoordinator.route({"action": "clarify"}), "clarify")
        self.assertEqual(AgentCoordinator.route({"action": "answer"}), "answer")
        self.assertEqual(AgentCoordinator.route({"action": "search"}), "retrieve")

    def test_offline_pipeline_still_returns_recommendations(self):
        reply = self.agent.chat(
            "four-agent-offline",
            "Хочу кооперативную игру на ПК, лёгкую, любой бюджет",
        )
        self.assertTrue(reply.results)
        self.assertEqual(reply.trace, ["understand", "retrieve", "rank", "explain"])
        self.assertEqual(reply.diagnostics["agents"]["retrieval"], "vector")
        self.assertEqual(reply.diagnostics["agents"]["ranking"], "deterministic")
        self.assertEqual(reply.diagnostics["agents"]["quality"], "template")


class FourLLMAgentsTest(unittest.TestCase):
    class FakeAgentLLM:
        available = True
        model = "fake-specialist-model"

        def __init__(self, invalid_ranking=False):
            self.calls = []
            self.invalid_ranking = invalid_ranking

        def json(self, system, user):
            self.calls.append(system)
            payload = json.loads(user)
            if system.startswith("Ты — модуль понимания"):
                return {
                    "intent": "search", "query_en": "cozy relaxing adventure exploration",
                    "games": [], "include_tags": [], "exclude_tags": [],
                    "platform": "PC", "difficulty": None, "budget": None,
                    "coop": None, "max_hours": None, "shorter": False,
                }
            if system.startswith("Ты — Retrieval Agent"):
                return {"queries": ["cozy adventure exploration game", "relaxing story-driven game"]}
            if system.startswith("Ты — Ranking Agent"):
                if self.invalid_ranking:
                    return {"ordered_ids": ["made-up-game-id"] * 5}
                return {"ordered_ids": list(reversed(payload["candidate_ids"]))}
            if system.startswith("Ты консультант по видеоиграм"):
                return {"explanations": {
                    item["id"]: "Подходит по жанрам и особенностям из карточки каталога."
                    for item in payload["games"]
                }}
            return None

    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog()

    def test_each_of_four_agents_makes_its_own_llm_call(self):
        llm = self.FakeAgentLLM()
        agent = GameMatchAgent(catalog=self.catalog, llm=llm)
        reply = agent.chat(
            "four-llm-agents",
            "Хочу спокойную приключенческую игру на ПК, неважно сложность, бюджет и кооператив",
        )
        self.assertEqual(len(reply.results), 5)
        self.assertEqual(reply.diagnostics["agents"], {
            "planner": "llm", "retrieval": "llm", "ranking": "llm", "quality": "llm",
        })
        expected = (
            "Ты — модуль понимания",
            "Ты — Retrieval Agent",
            "Ты — Ranking Agent",
            "Ты консультант по видеоиграм",
        )
        self.assertEqual(len(llm.calls), 4)
        for prefix in expected:
            self.assertTrue(any(prompt.startswith(prefix) for prompt in llm.calls), prefix)
        self.assertTrue(all(item["id"] in self.catalog.by_id for item in reply.results))
        self.assertTrue(all("PC" in item["platforms"] for item in reply.results))

    def test_invalid_ranking_ids_are_rejected_and_fallback_is_used(self):
        llm = self.FakeAgentLLM(invalid_ranking=True)
        agent = GameMatchAgent(catalog=self.catalog, llm=llm)
        reply = agent.chat(
            "four-llm-invalid-rank",
            "Хочу спокойную приключенческую игру на ПК, неважно сложность, бюджет и кооператив",
        )
        self.assertEqual(reply.diagnostics["agents"]["ranking"], "deterministic")
        self.assertTrue(reply.results)
        self.assertTrue(all(item["id"] in self.catalog.by_id for item in reply.results))


if __name__ == "__main__":
    unittest.main()
