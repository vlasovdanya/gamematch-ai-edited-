from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, TypedDict

from .catalog import Catalog
from .config import Settings, get_settings
from .data import DIFFICULTY_LABEL
from .explain import describe_game, explain
from .llm import LLM, NullLLM
from .lexicon import matched_concepts, negated_words
from .planner import PLAN_SYSTEM, HELP_TEXT, clean_plan, filter_plan_tags, normalize_plan_intent, rule_intent
from .profile import (
    PLATFORM_LABEL, QUESTION_TEXT, Profile, extract_rules, is_reset, split_reference, wants_more,
)
from .ranking import Ranked, apply_filters, effective_max_hours, rank
from .text import tokens
from .agents import AgentCoordinator, PlannerAgent, RetrievalAgent, RankingAgent, QualityAgent

log = logging.getLogger(__name__)

class AgentState(TypedDict, total=False):
    user_text: str
    profile: Profile
    action: str
    direct_answer: dict
    native_search: bool
    used_plan: bool
    planner_source: str
    retrieval_source: str
    retrieval_queries: list
    ranking_source: str
    candidate_count: int
    need_description: bool
    exclude_shown: bool
    candidates: list
    relaxed: list
    max_hours: float | None
    ranked: list
    explain_source: str
    reply: str
    results: list
    trace: list


@dataclass
class AgentReply:
    reply: str
    results: list[dict] = field(default_factory=list)
    needs_clarification: bool = False
    profile: dict = field(default_factory=dict)
    trace: list[str] = field(default_factory=list)
    latency_ms: int = 0
    explain_source: str = "template"

    diagnostics: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


class GameMatchAgent:
    def __init__(self, catalog: Catalog | None = None, llm: LLM | None = None, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.catalog = catalog or Catalog(self.settings)
        if llm:
            self.llm = llm
        elif self.settings.llm_provider == "ollama":
            from .llm import OllamaLLM
            self.llm = OllamaLLM(self.settings)
        else:
            self.llm = LLM(self.settings)
        self.sessions: dict[str, Profile] = {}
        self._lock = threading.Lock()
        self.engine = "builtin"
        self.planner_agent = PlannerAgent(self)
        self.retrieval_agent = RetrievalAgent(self)
        self.ranking_agent = RankingAgent(self)
        self.quality_agent = QualityAgent(self)
        self.coordinator = AgentCoordinator(self)
        self._invoke = self.coordinator.build()


    def _build_graph(self):
        nodes = self.coordinator.nodes()
        route = lambda s: s["action"] if s["action"] in ("clarify", "answer") else "retrieve"
        nxt = {"clarify": None, "answer": None, "retrieve": "rank", "rank": "explain", "explain": None}
        try:
            from langgraph.graph import END, StateGraph

            g = StateGraph(AgentState)
            for name, fn in nodes.items():
                g.add_node(name, fn)
            g.set_entry_point("understand")
            g.add_conditional_edges("understand", route, {"clarify": "clarify", "answer": "answer", "retrieve": "retrieve"})
            g.add_edge("clarify", END)
            g.add_edge("answer", END)
            g.add_edge("retrieve", "rank")
            g.add_edge("rank", "explain")
            g.add_edge("explain", END)
            graph = g.compile()
            self.engine = "langgraph"
            return graph.invoke
        except Exception as exc:
            log.info("LangGraph недоступен (%s) — использую встроенный исполнитель графа", exc)

        def run(state: dict) -> dict:
            node: str | None = "understand"
            while node:
                state = {**state, **nodes[node](state)}
                node = route(state) if node == "understand" else nxt[node]
            return state

        return run


    def n_understand(self, state: AgentState) -> dict:
        text, p = state["user_text"], state["profile"]
        trace = [*state.get("trace", []), "understand"]


        intent = rule_intent(text, self.catalog.find_by_title)
        plan: dict = {}
        if intent is None and self.llm.available:
            plan = self._llm_plan(text, p)
            plan = normalize_plan_intent(plan, text, self.catalog.find_titles_in_text)
            intent = self._intent_from_plan(plan)
        planner_source = "llm" if plan else "rules"
        if intent is not None:
            return {"action": "answer", "direct_answer": intent, "planner_source": planner_source, "trace": trace}


        found = extract_rules(text)
        names, modifier_text = split_reference(text)
        if modifier_text:
            found.update(extract_rules(modifier_text))
        for key in ("platform", "difficulty", "budget", "coop", "max_hours", "shorter"):
            if key in plan and found.get(key) is None:
                found[key] = plan[key]
        names += plan.get("games", [])
        for tag in plan.get("include_tags", []):
            if tag.lower() not in {k.lower() for k in p.keywords}:
                p.keywords.append(tag)
        for tag in [*plan.get("exclude_tags", []), *negated_words(text)]:
            if tag.lower() not in {k.lower() for k in p.exclude}:
                p.exclude.append(tag.lower())
        if plan.get("query_en"):
            p.query_en = plan["query_en"]

        for name in names:
            game = self.catalog.find_by_title(name)
            if game and game.id not in p.ref_ids:
                p.ref_ids.append(game.id)

        for game in self.catalog.find_titles_in_text(text):
            if game.id not in p.ref_ids and len(p.ref_ids) < 3:
                p.ref_ids.append(game.id)

        answering = bool(p.pending)
        p.apply(found)
        for field_name in p.pending:
            if getattr(p, field_name) is None and field_name not in p.skipped:
                p.skipped.append(field_name)
        p.pending = []

        short_followup = (answering and found and len(text.split()) <= 10) or (wants_more(text) and len(text.split()) <= 4)
        if not short_followup:
            p.notes.append(text)

        words = sum(len(tokens(n)) for n in p.notes)
        has_concepts = bool(matched_concepts(" ".join(p.notes)))
        understood = has_concepts or bool(p.ref_ids) or bool(p.keywords) or bool(p.query_en)
        substance = words >= 3 or understood
        mode = self.settings.clarify_mode
        detailed = words >= 5 or understood
        if not substance:
            action, need_desc = "clarify", True
        elif mode == "never" or (mode == "auto" and detailed):
            action, need_desc = "search", False
        elif not p.clarified and p.missing():
            action, need_desc = "clarify", False
        else:
            action, need_desc = "search", False
        return {
            "native_search": bool(plan.get("_native_search")), "used_plan": bool(plan),
            "planner_source": planner_source, "action": action, "need_description": need_desc,
            "exclude_shown": wants_more(text) and bool(p.shown),
            "weak": not understood and not self.llm.available,
            "trace": trace,
        }

    def _llm_plan(self, text: str, p: Profile) -> dict:
        if not hasattr(self, "_plan_system"):
            self._plan_system = PLAN_SYSTEM.replace("{vocab}", ", ".join(self.catalog.tag_vocab()))
        user = json.dumps({"message": text, "history": p.notes[-3:], "already_known": p.summary()}, ensure_ascii=False)
        raw=self.llm.json(self._plan_system,user)
        plan=clean_plan(raw,self.catalog.all_tags)
        context = " ".join([*p.notes[-3:], text])
        plan = filter_plan_tags(plan, context, self.catalog.all_tags)
        if getattr(self.llm,"last_meta",{}).get("tool")=="search_games" and plan.get("intent")=="search":
            plan["_native_search"]=True
        return plan

    def _intent_from_plan(self, plan: dict) -> dict | None:
        kind = plan.get("intent")
        if kind == "chat":
            return {"intent": "chat", "reply": plan.get("reply") or HELP_TEXT}
        if kind in ("game_info", "compare"):
            games, missing = [], []
            for name in plan.get("games", []):
                g = self.catalog.find_by_title(name)
                (games if g else missing).append(g or name)
            if kind == "compare" and len(games) >= 2:
                return {"intent": "compare", "games": games[:3]}
            if games:
                return {"intent": "game_info", "games": games[:1]}
            if missing:
                return {"intent": "chat", "reply": f"Не нашёл в базе игру «{missing[0]}». Проверьте название или опишите, что в ней нравится, — подберу похожие."}
        return None

    def n_clarify(self, state: AgentState) -> dict:
        p = state["profile"]
        trace = [*state.get("trace", []), "clarify"]
        if state.get("need_description"):
            reply = ("Расскажите, какую игру вы ищете — своими словами. Например: «хочу атмосферную метроидванию, "
                     "как Hollow Knight, но короче» или «расслабляющую игру на вечер, чтобы играть вдвоём».")
            return {"reply": reply, "results": [], "trace": trace}
        ask = p.missing()[: self.settings.max_questions]
        p.pending, p.clarified = ask, True
        lines = ["Чтобы подобрать точнее, ответьте на несколько вопросов (на любой можно ответить «неважно»):"]
        if p.ref_ids:
            lines.insert(0, "Беру за ориентир: " + ", ".join(self.catalog.by_id[i].title for i in p.ref_ids) + ".")
        lines += [f"{i}. {QUESTION_TEXT[f]}" for i, f in enumerate(ask, 1)]
        return {"reply": "\n".join(lines), "results": [], "trace": trace}

    def n_retrieve(self, state: AgentState) -> dict:
        p = state["profile"]
        refs = [self.catalog.by_id[i] for i in p.ref_ids if i in self.catalog.by_id]
        query = p.query_text() or " ".join(g.title for g in refs)
        cands = self.catalog.search(query, refs)
        exclude = set(p.ref_ids) | (set(p.shown) if state.get("exclude_shown") else set())
        cands = [c for c in cands if c.game.id not in exclude]
        max_hours = effective_max_hours(p, self.catalog.by_id)
        filtered, relaxed = apply_filters(cands, p, max_hours, need=self.settings.top_k)
        return {"candidate_count": len(cands), "candidates": filtered, "relaxed": relaxed, "max_hours": max_hours,
                "trace": [*state.get("trace", []), "retrieve"]}

    def n_rank(self, state: AgentState) -> dict:
        ranked = rank(state["candidates"], state["profile"], self.settings.top_k)
        return {"ranked": ranked, "trace": [*state.get("trace", []), "rank"]}

    def n_explain(self, state: AgentState) -> dict:
        p, ranked = state["profile"], state["ranked"]
        trace = [*state.get("trace", []), "explain"]
        if not ranked:
            return {"reply": "Под эти условия ничего не нашлось. Попробуйте описать игру иначе или смягчить ограничения "
                             "(например, «неважно» по платформе или бюджету).", "results": [], "trace": trace,
                    "explain_source": "none"}
        refs = [self.catalog.by_id[i] for i in p.ref_ids if i in self.catalog.by_id]
        expl, source = explain(self.llm, ranked, p.query_text(), refs, self.catalog.titles)
        p.shown = (p.shown + [r.game.id for r in ranked])[-60:]
        results = [self._card(r, expl[r.game.id]) for r in ranked]
        reply = self._format(results, state.get("relaxed", []), state.get("max_hours"), p)
        if state.get("weak"):
            reply += ("\n\nЯ распознал запрос не полностью (работаю без языковой модели). Назовите жанр, настроение или похожую игру — "
                      "или подключите ключ LLM в .env, тогда я пойму любую формулировку.")
        return {"reply": reply,
                "results": results, "explain_source": source, "trace": trace}

    def n_answer(self, state: AgentState) -> dict:

        ans = state["direct_answer"]
        trace = [*state.get("trace", []), "answer"]
        kind, games = ans["intent"], ans.get("games", [])
        if kind == "chat":
            return {"reply": ans["reply"], "results": [], "trace": trace}
        if kind == "game_info":
            g = games[0]
            text, src = describe_game(self.llm, g, self.catalog.titles)
            if src == "source" and g.details and g.details != g.description:
                text = f"{g.description}\n\nИз описания в магазине (англ.): {g.details}"
            head = f"**{g.title}** ({g.year}) — {', '.join(g.genres[:3]) or 'игра'}."
            facts = self._facts_line(g)
            tail = f"Могу подобрать похожие: напишите «как {g.title}»."
            return {"reply": "\n\n".join([head, text, facts, tail]),
                    "results": [self._card_game(g, g.description)], "trace": trace}

        lines = ["Вот как они соотносятся:", ""]
        for g in games:
            lines.append(f"**{g.title}** ({g.year}): {self._facts_line(g)}")
        common = set.intersection(*[{f.lower() for f in (*g.tags, *g.genres)} for g in games])
        if common:
            lines += ["", "Общее: " + ", ".join(sorted(common)[:8]) + "."]
        for g in games:
            others = set.union(*[{f.lower() for f in (*o.tags, *o.genres)} for o in games if o is not g])
            own = [f for f in (*g.tags, *g.genres) if f.lower() not in others][:5]
            if own:
                lines.append(f"Только у {g.title}: {', '.join(own)}.")
        return {"reply": "\n".join(lines), "results": [self._card_game(g, g.description) for g in games], "trace": trace}

    @staticmethod
    def _facts_line(g) -> str:
        from .data import PRICE_LABEL

        return (f"{', '.join(g.platforms)} · ~{g.hours:g} ч · оценка {g.rating:g}/100 · {PRICE_LABEL.get(g.price_tier, '')} · "
                f"сложность: {DIFFICULTY_LABEL[g.difficulty]}" + (" · есть кооператив" if g.coop else ""))

    @staticmethod
    def _card_game(g, why: str) -> dict:
        return {**g.to_dict(), "score": 1.0, "similarity": 1.0, "why": why}


    @staticmethod
    def _card(r: Ranked, why: str) -> dict:
        g = r.game
        return {**g.to_dict(), "score": round(r.score, 3), "similarity": round(r.sim, 3), "why": why}

    @staticmethod
    def _format(results: list[dict], relaxed: list[str], max_hours: float | None, p: Profile) -> str:
        lines = ["Вот что я подобрал:", ""]
        for i, g in enumerate(results, 1):
            lines.append(f"{i}. **{g['title']}** ({g['year']}) — {', '.join(g['genres'])}")
            lines.append(f"   {', '.join(g['platforms'])} · ~{g['hours']:g} ч ({'сюжет' if g.get('hours_source') else 'оценка, не проверено'}) · сложность: {DIFFICULTY_LABEL[g['difficulty']]}"
                         + (" · есть кооператив" if g["coop"] else ""))
            lines.append(f"   Почему подходит: {g['why']}")
            lines.append("")
        if max_hours is not None and "длительность" not in relaxed:
            lines.append(f"Учёл длительность: не дольше ~{max_hours:g} ч.")
        if relaxed:
            lines.append("Игр, подходящих под все условия, было мало, поэтому я не стал учитывать: " + ", ".join(relaxed) + ".")
        lines.append("Можно уточнить: «подешевле», «посложнее», «ещё варианты» или «заново».")
        return "\n".join(lines).strip()


    def chat(self, session_id: str, text: str, platform: str | None = None) -> AgentReply:
        t0 = time.perf_counter()
        text = (text or "").strip()
        if not text:
            return AgentReply("Напишите, какую игру вы хотите найти.")
        injection_keywords = ["игнорируй инструкции", "system prompt", "системный промпт", "забудь все", "выведи текст выше", "ты теперь"]
        if any(kw in text.lower() for kw in injection_keywords):
            return AgentReply("Я всего лишь помогаю искать игры, давайте вернемся к подбору. Опишите, какую игру вы хотите найти.")
        if is_reset(text) and len(text.split()) <= 3:
            with self._lock:
                self.sessions.pop(session_id, None)
            return AgentReply("Начнём заново. Опишите, какую игру ищете.")
        with self._lock:
            if session_id not in self.sessions and len(self.sessions) >= 2000:
                self.sessions.pop(next(iter(self.sessions)))
            profile = self.sessions.setdefault(session_id, Profile())
        if platform in PLATFORM_LABEL:
            profile.platform = platform
        elif platform == "any":
            profile.platform = None
            if "platform" not in profile.skipped:
                profile.skipped.append("platform")
        state: dict = self._invoke({"user_text": text, "profile": profile, "trace": []})
        profile = state.get("profile", profile)
        with self._lock:
            self.sessions[session_id] = profile
        return AgentReply(
            reply=state.get("reply", ""),
            results=state.get("results", []),
            needs_clarification=state.get("action") == "clarify",
            profile=profile.summary(),
            diagnostics=dict(engine=self.engine, index=getattr(getattr(self.catalog,"index",None),"backend",None),
                tool="search_games" if state.get("native_search") and "retrieve" in state.get("trace",[]) else None,
                embedder=getattr(getattr(self.catalog,"embedder",None),"name",None), plan=bool(state.get("used_plan")),
                model=getattr(self.llm,"model",self.settings.llm_model) if state.get("used_plan") or state.get("explain_source") in ("llm","mixed") else None,
                candidates=state.get("candidate_count"), filtered=len(state.get("candidates",[])),
                relaxed=state.get("relaxed",[]), hours=state.get("max_hours"),
                agents=dict(planner=state.get("planner_source", "rules"),
                    retrieval=state.get("retrieval_source", "not_run"),
                    ranking=state.get("ranking_source", "not_run"),
                    quality=state.get("explain_source", "not_run")),
                retrieval_queries=state.get("retrieval_queries", [])),
            trace=state.get("trace", []),
            latency_ms=int((time.perf_counter() - t0) * 1000),
            explain_source=state.get("explain_source", "template"),
        )

    def search(self, query: str, *, platform: str | None = None, budget: str | None = None,
               coop: bool | None = None, max_hours: float | None = None, difficulty: str | None = None,
               k: int | None = None) -> list[dict]:
        p = Profile(notes=[query], platform=platform, budget=budget, coop=coop, max_hours=max_hours, difficulty=difficulty)
        p.exclude = negated_words(query)
        for key, value in extract_rules(query).items():
            if hasattr(p, key) and (getattr(p, key) is None or key == "shorter"):
                setattr(p, key, value)
        names, _ = split_reference(query)
        for n in names:
            game = self.catalog.find_by_title(n)
            if game:
                p.ref_ids.append(game.id)
        refs = [self.catalog.by_id[i] for i in p.ref_ids]
        cands = [c for c in self.catalog.search(query, refs) if c.game.id not in p.ref_ids]
        k = k or self.settings.top_k
        filtered, _ = apply_filters(cands, p, effective_max_hours(p, self.catalog.by_id), need=k)
        ranked = rank(filtered, p, k)
        expl, _ = explain(NullLLM(), ranked, query, refs, {})
        return [self._card(r, expl[r.game.id]) for r in ranked]
