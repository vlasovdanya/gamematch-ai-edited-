"""Quality Agent — Ангелина: grounded explanations and output quality checks."""
from ..explain import explain

class QualityAgent:
    name = "quality"
    owner = "Ангелина"
    responsibility = "LLM-written evidence-grounded explanations, hallucination guard and response quality"

    def __init__(self, service):
        self.service = service

    def run(self, state):
        p, ranked = state["profile"], state["ranked"]
        trace = [*state.get("trace", []), "explain"]
        if not ranked:
            return {"reply": "Под эти условия ничего не нашлось. Попробуйте описать игру иначе или смягчить ограничения (например, «неважно» по платформе или бюджету).",
                    "results": [], "trace": trace, "explain_source": "none"}
        refs = [self.service.catalog.by_id[i] for i in p.ref_ids if i in self.service.catalog.by_id]
        explanations, source = explain(self.service.llm, ranked, p.query_text(), refs, self.service.catalog.titles)
        p.shown = (p.shown + [r.game.id for r in ranked])[-60:]
        results = [self.service._card(r, explanations[r.game.id]) for r in ranked]
        reply = self.service._format(results, state.get("relaxed", []), state.get("max_hours"), p)
        if state.get("weak"):
            reply += ("\n\nЯ распознал запрос не полностью (работаю без языковой модели). Назовите жанр, настроение или похожую игру — "
                      "или подключите ключ LLM в .env, тогда я пойму любую формулировку.")
        return {"reply": reply, "results": results, "explain_source": source, "trace": trace}
