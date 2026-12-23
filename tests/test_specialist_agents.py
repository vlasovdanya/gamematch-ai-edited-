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


if __name__ == "__main__":
    unittest.main()
