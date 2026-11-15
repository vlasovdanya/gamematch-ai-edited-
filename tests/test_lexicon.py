import dataclasses
import unittest
from pathlib import Path

import tests
from gamematch.catalog import Catalog
from gamematch.config import get_settings
from gamematch.data import Game
from gamematch.lexicon import concept_coverage, expand_query, matched_concepts

BIG = Path(__file__).resolve().parent.parent / "data" / "games_steam.csv"


class LexiconTest(unittest.TestCase):
    def test_concepts_ru_en(self):
        found = matched_concepts("страшный хоррор на вечер с друзьями")
        flat = {w for c in found for w in c}
        self.assertIn("horror", flat)
        self.assertIn("co-op", flat)
        self.assertEqual(len(found), 2)

    def test_negation_is_not_expanded(self):
        self.assertEqual(matched_concepts("игра без хоррора"), [])
        self.assertNotIn("horror", expand_query("без хоррора"))

    def test_english_query(self):
        flat = {w for c in matched_concepts("cozy farming sim") for w in c}
        self.assertTrue({"cozy", "farming"} <= flat)

    def test_coverage_requires_all_concepts(self):
        concepts = matched_concepts("страшный хоррор с друзьями")
        both = concept_coverage(concepts, "horror | co-op | indie", "")
        one = concept_coverage(concepts, "horror | singleplayer", "")
        self.assertEqual(both, 1.0)
        self.assertLess(one, both)


class GameLinksTest(unittest.TestCase):
    def _game(self, **kw):
        base = dict(id="x", title="A & B", aliases=(), year=2020, genres=(), tags=(), platforms=("PC",), difficulty="easy",
                    price_tier="low", hours=5.0, coop=False, rating=80.0, description="d")
        return Game(**{**base, **kw})

    def test_cover_and_store_urls(self):
        g = self._game(steam_appid=620)
        self.assertTrue(g.cover_url.endswith("/steam/apps/620/header.jpg"))
        self.assertEqual(g.store_url, "https://store.steampowered.com/app/620/")

    def test_no_appid_gives_search_link_and_no_cover(self):
        g = self._game()
        self.assertEqual(g.cover_url, "")
        self.assertIn("term=A+%26+B", g.store_url)


@unittest.skipUnless(BIG.exists(), "большая база не собрана (scripts/build_steam_db.py)")
class BigCatalogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog(dataclasses.replace(get_settings(), data_path=BIG))

    def test_size(self):
        self.assertGreater(len(self.catalog.games), 5000)

    def test_horror_coop_query_finds_matching_tags(self):
        hits = [c.game for c in self.catalog.search("страшный хоррор с друзьями")][:60]
        good = [g for g in hits if any("horror" in t.lower() for t in g.tags) and g.coop]
        self.assertGreater(len(good), 5)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(BIG.exists(), "большая база не собрана (scripts/build_steam_db.py)")
class PlannerWithLlmTest(unittest.TestCase):



    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog(dataclasses.replace(get_settings(), data_path=BIG))

    def _agent(self, plan):
        from gamematch.agent import GameMatchAgent

        class Fake:
            available = True

            def json(self, system, user):
                return plan if system.startswith("Ты — модуль понимания") else {"explanations": {}}

        return GameMatchAgent(catalog=self.catalog, llm=Fake())

    def test_free_form_query_uses_tags_and_exclusions(self):
        plan = {"intent": "search", "include_tags": ["Cozy", "Выдумка", "Farming Sim"], "exclude_tags": ["Horror"],
                "query_en": "a relaxing farming game", "platform": "Switch", "games": []}
        a = self._agent(plan)
        a.chat("p1", "хочу во что-нибудь залипнуть после работы, но без хоррора и чтобы не нервничать")
        r = a.chat("p1", "любая сложность, любой бюджет, кооп неважно")
        prof = a.sessions["p1"]
        self.assertEqual(prof.platform, "Switch")
        self.assertIn("horror", prof.exclude)
        self.assertNotIn("Выдумка", prof.keywords)
        self.assertTrue(r.results)

    def test_chat_and_unknown_game(self):
        a = self._agent({"intent": "chat", "reply": "Я бот для подбора игр."})
        self.assertEqual(a.chat("p2", "ты вообще кто?").reply, "Я бот для подбора игр.")
        a = self._agent({"intent": "game_info", "games": ["Несуществующая игра XYZ"]})
        self.assertIn("Не нашёл", a.chat("p3", "а что за игра Несуществующая игра XYZ?").reply)
