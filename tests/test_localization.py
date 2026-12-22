import csv
from pathlib import Path
import unittest

from gamematch.facets import facets

DATA = Path(__file__).resolve().parents[1] / "data"


class LocalizationTests(unittest.TestCase):
    def test_detective_is_not_a_request_for_kids_games(self):
        groups = facets("хочу детектив")
        self.assertEqual(len(groups),1)
        self.assertIn("detective", groups[0])
        self.assertTrue(any("семейная" in g for g in facets("для детей")))

    def test_only_direct_translations_added(self):
        with (DATA/"tag_ru.tsv").open(encoding="utf-8-sig") as file:
            table = {k.lower():v for k,v in csv.reader(file, delimiter="\t")}
        with (DATA/"games_source.csv").open(encoding="utf-8") as original, (
            DATA/"games_steam.csv").open(encoding="utf-8") as current:
            for a,b in zip(csv.DictReader(original),csv.DictReader(current),strict=True):
                src = a.pop("tags").split(";")
                new = b.pop("tags").split(";")
                self.assertEqual(a,b)
                self.assertEqual(src,new[:len(src)])
                expected = {table[t.lower()] for t in src if t.lower() in table}
                self.assertEqual(set(new),set(src)|expected)

