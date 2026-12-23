"""Deterministic coordinator for the four specialist agents."""
import logging

log = logging.getLogger(__name__)

class AgentCoordinator:
    def __init__(self, service):
        self.service = service

    def nodes(self):
        s = self.service
        return {"understand": s.planner_agent.run, "clarify": s.n_clarify,
                "retrieve": s.retrieval_agent.run, "rank": s.ranking_agent.run,
                "explain": s.quality_agent.run, "answer": s.n_answer}

    @staticmethod
    def route(state):
        return state["action"] if state["action"] in ("clarify", "answer") else "retrieve"

    def build(self):
        s = self.service
        nodes = self.nodes()
        next_node = {"clarify": None, "answer": None, "retrieve": "rank", "rank": "explain", "explain": None}
        try:
            from langgraph.graph import END, StateGraph
            from ..agent import AgentState
            graph = StateGraph(AgentState)
            for name, fn in nodes.items():
                graph.add_node(name, fn)
            graph.set_entry_point("understand")
            graph.add_conditional_edges("understand", self.route,
                {"clarify": "clarify", "answer": "answer", "retrieve": "retrieve"})
            graph.add_edge("clarify", END)
            graph.add_edge("answer", END)
            graph.add_edge("retrieve", "rank")
            graph.add_edge("rank", "explain")
            graph.add_edge("explain", END)
            s.engine = "langgraph"
            return graph.compile().invoke
        except Exception as exc:
            log.info("LangGraph недоступен (%s) — использую встроенный исполнитель координатора", exc)

        def run(state):
            node = "understand"
            while node:
                state = {**state, **nodes[node](state)}
                node = self.route(state) if node == "understand" else next_node[node]
            return state
        return run
