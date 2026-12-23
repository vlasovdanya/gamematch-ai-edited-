"""Ranking Agent — Данил: preference scoring and top-k selection."""
from ..ranking import rank

class RankingAgent:
    name = "ranking"
    owner = "Данил"
    responsibility = "deterministic ranking, preference scoring and top-k selection"

    def __init__(self, service):
        self.service = service

    def run(self, state):
        ranked = rank(state["candidates"], state["profile"], self.service.settings.top_k)
        return {"ranked": ranked, "trace": [*state.get("trace", []), "rank"]}
