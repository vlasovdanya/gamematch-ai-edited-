import importlib.util
import unittest
from pathlib import Path
from unittest import mock

import tests

SPEC = importlib.util.spec_from_file_location("import_rawg", Path(__file__).resolve().parent.parent / "scripts" / "import_rawg.py")
rawg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rawg)


GAME = {
    "id": 3498, "name": "Grand Theft Auto V", "released": "2013-09-17", "background_image": "https://media.rawg.io/x.jpg",
    "rating": 4.47, "metacritic": 92, "playtime": 74, "added": 20000,
    "platforms": [{"platform": {"name": "PC"}}, {"platform": {"name": "PlayStation 5"}}, {"platform": {"name": "Xbox Series S/X"}},
                  {"platform": {"name": "PlayStation 4"}}],
    "genres": [{"name": "Action"}, {"name": "Adventure"}],
    "tags": [{"name": "Open World", "language": "eng"}, {"name": "Multiplayer", "language": "eng"}, {"name": "Co-op", "language": "eng"},
             {"name": "Одиночная игра", "language": "rus"}],
}


class ImportRawgTest(unittest.TestCase):
    def test_convert(self):
        row = rawg.convert(GAME, {"description_raw": "Open world crime game. " * 30})
        self.assertEqual(row["platforms"], "PC;PlayStation;Xbox")
        self.assertEqual(row["hours"], 74.0)
        self.assertEqual(row["coop"], 1)
        self.assertEqual(row["rating"], 92.0)
        self.assertNotIn("Одиночная", row["tags"])
        self.assertTrue(row["description"].endswith("…"))
        self.assertEqual(row["price_tier"], "unknown")

    def test_game_without_known_platform_is_skipped(self):
        g = {**GAME, "platforms": [{"platform": {"name": "Atari 2600"}}]}
        self.assertIsNone(rawg.convert(g))

    def test_merge_adds_platforms_to_steam_game_and_appends_new(self):
        base = [{"id": "grand-theft-auto-v", "title": "Grand Theft Auto V", "platforms": "PC", "hours": 8.0, "details": "",
                 "image": "", "steam_appid": "271590"}]
        console_only = {**GAME, "id": 1, "name": "Bloodborne", "platforms": [{"platform": {"name": "PlayStation 4"}}]}
        rows = [rawg.convert(GAME), rawg.convert(console_only)]
        out = rawg.merge(base, rows)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["platforms"], "PC;PlayStation;Xbox")
        self.assertEqual(out[0]["hours"], 74.0)
        self.assertEqual(out[0]["image"], "")
        self.assertEqual(out[1]["title"], "Bloodborne")

    def test_collect_follows_pages(self):
        pages = [{"results": [GAME], "next": "x"}, {"results": [{**GAME, "id": 2, "name": "B"}], "next": None}]
        with mock.patch.object(rawg, "fetch_json", side_effect=pages):
            games = rawg.collect("key", "4", pages=5, sleep=0)
        self.assertEqual(len(games), 2)


if __name__ == "__main__":
    unittest.main()
