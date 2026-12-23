"""Ranking Agent — Данил: model-assisted ordering within a deterministically filtered pool."""
import json

from ..ranking import rank


RANKING_SYSTEM = (
    "Ты — Ranking Agent Данила. Тебе передан запрос игрока и список кандидатов ИЗ КАТАЛОГА. "
    "Расположи кандидатов от наиболее подходящего к наименее подходящему, учитывая жанр, настроение, "
    "референсные игры, предпочтения и игровые особенности из карточек. Условия в поле hard_constraints "
    "уже проверены кодом: не пытайся их ослаблять. Используй только переданные ID, каждый не более одного раза. "
    "Не добавляй игры и не возвращай названия. Верни ID в порядке убывания соответствия в JSON "
    "вида {\"ordered_ids\":[\"catalog_id\"]}."
)


class RankingAgent:
    name = "ranking"
    owner = "Данил"
    responsibility = "hybrid candidate ranking, model-assisted ordering and top-k selection"

    def __init__(self, service):
        self.service = service

    def _llm_order(self, pool, profile):
        llm = self.service.llm
        if not getattr(llm, "available", False) or not pool:
            return None
        candidates = []
        for item in pool:
            game = item.game
            candidates.append({
                "id": game.id,
                "title": game.title,
                "genres": game.genres[:8],
                "tags": game.tags[:14],
                "platforms": game.platforms,
                "difficulty": game.difficulty,
                "price_tier": game.price_tier,
                "coop": game.coop,
                "hours": game.hours,
                "similarity": round(item.sim, 4),
            })
        payload = {
            "query": profile.query_text()[:1200],
            "hard_constraints": profile.summary(),
            "candidate_ids": [item.game.id for item in pool],
            "minimum_results": min(self.service.settings.top_k, len(pool)),
            "candidates": candidates,
        }
        try:
            result = llm.json(RANKING_SYSTEM, json.dumps(payload, ensure_ascii=False))
        except Exception:
            return None
        ids = result.get("ordered_ids") if isinstance(result, dict) else None
        allowed = set(payload["candidate_ids"])
        if not isinstance(ids, list) or len(ids) < payload["minimum_results"]:
            return None
        if len(ids) > len(allowed) or any(not isinstance(value, str) or value not in allowed for value in ids):
            return None
        if len(set(ids)) != len(ids):
            return None
        return ids

    def run(self, state):
        pool_size = min(30, max(self.service.settings.top_k * 5, self.service.settings.top_k))
        deterministic = rank(state["candidates"], state["profile"], pool_size)
        ordered_ids = self._llm_order(deterministic, state["profile"])
        source = "deterministic"
        if ordered_ids:
            by_id = {item.game.id: item for item in deterministic}
            order = [by_id[game_id] for game_id in ordered_ids]
            used = set(ordered_ids)
            order.extend(item for item in deterministic if item.game.id not in used)
            deterministic = order
            source = "llm"
        ranked = deterministic[:self.service.settings.top_k]
        return {
            "ranked": ranked,
            "ranking_source": source,
            "trace": [*state.get("trace", []), "rank"],
        }
