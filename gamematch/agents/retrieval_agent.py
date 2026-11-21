"""Retrieval Agent — Михаил: catalog retrieval and hard candidate filters."""
from ..ranking import apply_filters, effective_max_hours

class RetrievalAgent:
    name = "retrieval"
    owner = "Михаил"
    responsibility = "catalog search, reference-game retrieval and hard candidate filters"

    def __init__(self, service):
        self.service = service

    def run(self, state):
        p = state["profile"]
        refs = [self.service.catalog.by_id[i] for i in p.ref_ids if i in self.service.catalog.by_id]
        query = p.query_text() or " ".join(g.title for g in refs)
        candidates = self.service.catalog.search(query, refs)
        excluded = set(p.ref_ids) | (set(p.shown) if state.get("exclude_shown") else set())
        candidates = [c for c in candidates if c.game.id not in excluded]
        max_hours = effective_max_hours(p, self.service.catalog.by_id)
        filtered, relaxed = apply_filters(candidates, p, max_hours, need=self.service.settings.top_k)
        return {"candidate_count": len(candidates), "candidates": filtered, "relaxed": relaxed,
                "max_hours": max_hours, "trace": [*state.get("trace", []), "retrieve"]}
