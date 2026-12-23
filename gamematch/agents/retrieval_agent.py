"""Retrieval Agent — Михаил: semantic query planning and grounded catalog retrieval."""
import json

from ..ranking import apply_filters, effective_max_hours


RETRIEVAL_SYSTEM = (
    "Ты — Retrieval Agent Михаила. Твоя задача — превратить запрос игрока и уже извлечённые ограничения "
    "в 1–2 короткие поисковые формулировки на английском для семантического индекса видеоигр. "
    "Сохраняй жанр, настроение, сеттинг, игровой цикл и пример игры. Не добавляй платформу, бюджет, кооператив "
    "или другие ограничения, которых нет во входных данных. Не называй конкретные игры, которых нет во входе. "
    "Не выбирай и не выдумывай результаты: ты только формируешь поисковые фразы для каталога. "
    "Верни только JSON: {\"queries\":[\"search phrase\"]}. Максимум две фразы."
)


class RetrievalAgent:
    name = "retrieval"
    owner = "Михаил"
    responsibility = "semantic query planning, catalog retrieval and hard candidate filters"

    def __init__(self, service):
        self.service = service

    def _query_variants(self, query, profile, refs):
        llm = self.service.llm
        if not getattr(llm, "available", False) or not query:
            return [query], "vector"
        payload = {
            "player_query": query[:1200],
            "known_preferences": profile.summary(),
            "reference_games": [g.title for g in refs],
            "catalog_tag_examples": self.service.catalog.tag_vocab(60),
        }
        try:
            raw = llm.json(RETRIEVAL_SYSTEM, json.dumps(payload, ensure_ascii=False))
        except Exception:
            raw = None
        values = raw.get("queries") if isinstance(raw, dict) else None
        if not isinstance(values, list):
            return [query], "vector"
        variants = []
        for value in values[:2]:
            if not isinstance(value, str):
                continue
            phrase = " ".join(value.split()).strip()
            if 4 <= len(phrase) <= 180 and phrase.casefold() != query.casefold() and phrase.casefold() not in {
                item.casefold() for item in variants
            }:
                variants.append(phrase)
        return ([query, *variants], "llm") if variants else ([query], "vector")

    def run(self, state):
        p = state["profile"]
        refs = [self.service.catalog.by_id[i] for i in p.ref_ids if i in self.service.catalog.by_id]
        query = (p.query_text() or " ".join(g.title for g in refs)).strip()
        queries, source = self._query_variants(query, p, refs)

        # The language model proposes phrases; actual results always come from the trusted local catalog.
        # Search the complete catalog before applying hard filters. A small ANN top-k
        # can otherwise hide every game on a requested platform or difficulty.
        limit = len(self.service.catalog.games)
        by_id = {}
        for phrase in queries:
            for candidate in self.service.catalog.search(phrase, refs, k=limit):
                current = by_id.get(candidate.game.id)
                if current is None or candidate.sim > current.sim:
                    by_id[candidate.game.id] = candidate
        candidates = list(by_id.values())

        excluded = set(p.ref_ids) | (set(p.shown) if state.get("exclude_shown") else set())
        candidates = [candidate for candidate in candidates if candidate.game.id not in excluded]
        max_hours = effective_max_hours(p, self.service.catalog.by_id)
        filtered, relaxed = apply_filters(candidates, p, max_hours, need=self.service.settings.top_k)
        return {
            "candidate_count": len(candidates),
            "candidates": filtered,
            "relaxed": relaxed,
            "max_hours": max_hours,
            "retrieval_source": source,
            "retrieval_queries": queries,
            "trace": [*state.get("trace", []), "retrieve"],
        }
