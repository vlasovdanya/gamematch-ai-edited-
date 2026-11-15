import unittest
from dataclasses import replace
from pathlib import Path
from gamematch.agent import GameMatchAgent
from gamematch.config import get_settings
from gamematch.profile import extract_rules
from gamematch.planner import normalize_plan_intent
from types import SimpleNamespace

class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(__file__).resolve().parents[1]/"data/games_steam.csv"
        cls.agent=GameMatchAgent(settings=replace(get_settings(),force_offline=True,data_path=path,clarify_mode="auto"))

    def test_beginner(self):
        for text in ("несложное", "не очень сложное", "нетрудную"):
            self.assertEqual(extract_rules(text)["difficulty"],"easy")
        self.agent.chat("beginner","Я новичок, хочу что-нибудь спокойное")
        answer=self.agent.chat("beginner","На ПК, несложное, для одного")
        self.assertEqual(len(answer.results),5)
        for g in answer.results:
            self.assertEqual(g["difficulty"],"easy")
            self.assertIn("PC",g["platforms"])

    def test_expert(self):
        answer=self.agent.chat("expert","Хочу сложную тактическую RPG на ПК с пошаговыми боями")
        self.assertEqual(len(answer.results),5)
        self.assertTrue(all(g["difficulty"]=="hard" and "PC" in g["platforms"] for g in answer.results))

    def test_reference(self):
        answer=self.agent.chat("reference","Хочу атмосферное, как Hollow Knight, но короче")
        ref=self.agent.catalog.by_id["hollow-knight"]
        self.assertEqual(len(answer.results),5)
        self.assertTrue(all(g["id"]!=ref.id and g["hours"]<ref.hours for g in answer.results))

class NativeToolsTests(unittest.TestCase):
    def test_allowed_tool(self):
        from unittest.mock import patch
        from gamematch.llm import OllamaLLM
        from gamematch.planner import PLAN_SYSTEM
        import os
        model=OllamaLLM(replace(get_settings(),force_offline=True))
        model._available=True
        fn={"name":"search_games","arguments":{"platform":"PC","query_en":"puzzle"}}
        result={"done":True,"message":{"tool_calls":[{"function":fn}]}}
        with patch.dict(os.environ,{"GAMEMATCH_TOOLS":"1"}),patch.object(model,"request",return_value=result) as req:
            self.assertEqual(model.json(PLAN_SYSTEM,"{}")["intent"],"search")
            self.assertEqual(req.call_args.args[1]["tools"][0]["function"]["name"],"search_games")
            fn["name"]="unknown"
            self.assertIsNone(model.json(PLAN_SYSTEM,"{}"))


class IntentNormalizationTests(unittest.TestCase):
    def setUp(self):
        self.hades = SimpleNamespace(id="hades", title="Hades")
        self.celeste = SimpleNamespace(id="celeste", title="Celeste")

    def finder(self, text):
        titles = {"hades": self.hades, "celeste": self.celeste}
        return [game for title, game in titles.items() if title in text.lower()]

    def test_search_request_cannot_become_chat(self):
        plan = {"intent": "chat", "reply": "Могу поболтать."}
        result = normalize_plan_intent(plan, "Посоветуй игру с красивым сюжетом", self.finder)
        self.assertEqual(result["intent"], "search")
        self.assertIsNone(result["reply"])

    def test_plain_chat_stays_chat(self):
        plan = {"intent": "chat", "reply": "Привет!"}
        result = normalize_plan_intent(plan, "Привет!", self.finder)
        self.assertEqual(result["intent"], "chat")

    def test_preference_query_cannot_be_game_info(self):
        plan = {"intent": "game_info", "games": []}
        result = normalize_plan_intent(plan, "Хочу стратегию с интересным сюжетом", self.finder)
        self.assertEqual(result["intent"], "search")
        self.assertEqual(result["games"], [])

    def test_explicit_game_info_is_preserved(self):
        plan = {"intent": "game_info", "games": ["Hades"]}
        result = normalize_plan_intent(plan, "Расскажи про Hades", self.finder)
        self.assertEqual(result["intent"], "game_info")


    def test_model_cannot_invent_game_info_title(self):
        plan = {"intent": "game_info", "games": ["Invented title"]}
        result = normalize_plan_intent(plan, "Расскажи про Hades", self.finder)
        self.assertEqual(result["intent"], "game_info")
        self.assertEqual(result["games"], ["Hades"])

    def test_model_cannot_invent_compare_titles(self):
        plan = {"intent": "compare", "games": ["Hades", "Invented title"]}
        result = normalize_plan_intent(plan, "Сравни Hades и Celeste", self.finder)
        self.assertEqual(result["intent"], "compare")
        self.assertEqual(result["games"], ["Hades", "Celeste"])

    def test_search_cue_variants(self):
        for query in ("Хочу игру с головоломками", "Ищу кооперативную игру", "Порекомендуй что-нибудь"):
            result = normalize_plan_intent({"intent": "chat", "reply": "..."}, query, self.finder)
            self.assertEqual(result["intent"], "search", query)

    def test_compare_requires_two_explicit_titles(self):
        plan = {"intent": "compare", "games": ["Hades", "Celeste"]}
        result = normalize_plan_intent(plan, "Сравни Hades и Celeste", self.finder)
        self.assertEqual(result["intent"], "compare")
        result = normalize_plan_intent(plan, "Сравни игры с красивым сюжетом", self.finder)
        self.assertEqual(result["intent"], "search")

    def test_unknown_explicit_game_question_is_preserved(self):
        plan = {"intent": "game_info", "games": ["Несуществующая игра XYZ"]}
        result = normalize_plan_intent(plan, "а что за игра Несуществующая игра XYZ?", self.finder)
        self.assertEqual(result["intent"], "game_info")
        self.assertEqual(result["games"], ["Несуществующая игра XYZ"])

    def test_thanks_followed_by_search_is_not_short_thanks(self):
        query = "Спасибо, а теперь подбери игру с головоломками"
        result = normalize_plan_intent(
            {"intent": "chat", "reply": "Пожалуйста!"},
            query,
            self.finder,
        )
        self.assertEqual(result["intent"], "search")
        self.assertIsNone(result["reply"])


class PlannerTagFilteringTests(unittest.TestCase):
    def test_irrelevant_model_tags_are_removed(self):
        from gamematch.planner import filter_plan_tags

        tags = {
            "horror": "Horror",
            "co-op": "Co-op",
            "open world": "Open World",
            "puzzle": "Puzzle",
        }
        plan = {"include_tags": ["Horror", "Co-op", "Open World", "Puzzle"]}
        result = filter_plan_tags(plan, "Хочу уютную головоломку", tags)
        self.assertEqual(result["include_tags"], ["Puzzle"])

    def test_relevant_tag_survives_query_expansion(self):
        from gamematch.planner import filter_plan_tags

        tags = {"co-op": "Co-op", "horror": "Horror"}
        result = filter_plan_tags(
            {"include_tags": ["Co-op", "Horror"]},
            "Ищу игру для двоих с друзьями",
            tags,
        )
        self.assertEqual(result["include_tags"], ["Co-op"])

    def test_compound_tag_is_matched_as_a_phrase(self):
        from gamematch.planner import filter_plan_tags

        tags = {"open world": "Open World", "story rich": "Story Rich"}
        result = filter_plan_tags(
            {"include_tags": ["Open World", "Story Rich"]},
            "Ищу игру с открытым миром и насыщенным сюжетом",
            tags,
        )
        self.assertEqual(result["include_tags"], ["Open World", "Story Rich"])

    def test_negated_preference_is_preserved_as_exclude_tag(self):
        from gamematch.planner import filter_plan_tags

        tags = {"horror": "Horror", "puzzle": "Puzzle"}
        result = filter_plan_tags(
            {"include_tags": ["Horror", "Puzzle"], "exclude_tags": ["Horror", "Puzzle"]},
            "Хочу головоломку, но без хорроров",
            tags,
        )
        self.assertEqual(result["include_tags"], ["Puzzle"])
        self.assertEqual(result["exclude_tags"], ["Horror"])

    def test_negation_with_preference_verb_is_recognized(self):
        from gamematch.lexicon import negated_words

        self.assertIn("horror", negated_words("Не хочу хоррор"))
        self.assertIn("horror", negated_words("Не люблю ужасы"))
        self.assertIn("horror", negated_words("Без хорроров"))
        self.assertEqual(negated_words("Хочу хоррор"), [])

    def test_negated_preference_does_not_become_include_tag(self):
        from gamematch.planner import filter_plan_tags

        tags = {"horror": "Horror"}
        result = filter_plan_tags(
            {"include_tags": ["Horror"], "exclude_tags": ["Horror"]},
            "Не хочу хоррор",
            tags,
        )
        self.assertEqual(result["include_tags"], [])
        self.assertEqual(result["exclude_tags"], ["Horror"])


class RussianExplanationTests(unittest.TestCase):
    def test_explanation_template_uses_russian_labels_only(self):
        from types import SimpleNamespace
        from gamematch.explain import template_explanation

        game = SimpleNamespace(
            tags=("Open World", "Story Rich"),
            genres=("RPG", "Adventure"),
            description="An English description that should not leak.",
            hours=12,
            difficulty="easy",
        )
        result = template_explanation(game, "open world story rich", [])
        self.assertIn("открытый мир", result)
        self.assertIn("насыщенный сюжет", result)
        self.assertIn("ролевая игра", result)
        self.assertNotRegex(result, r"[A-Za-z]")

    def test_explanation_guard_rejects_latin_tag_names(self):
        from types import SimpleNamespace
        from gamematch.explain import guard

        game = SimpleNamespace(id="one", to_dict=lambda: {"id": "one", "description": "описание"})
        self.assertFalse(guard("Подходит по тегу Open World для вас.", game, "", {}, set()))
        self.assertTrue(guard("Подходит по сочетанию игровых особенностей.", game, "", {}, set()))
