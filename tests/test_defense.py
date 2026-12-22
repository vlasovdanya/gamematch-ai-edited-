import unittest

from gamematch.facets import facets
from gamematch.profile import extract_rules
from evaluation.defense import check


class DefenseTests(unittest.TestCase):
    def test_inflected_terms(self):
        for text, word in [('ролевую игру','rpg'),('с тактическими боями','tactical')]:
            self.assertTrue(any(word in group for group in facets(text)))

    def test_hour_limit(self):
        for text in ['уложиться в 8 часов','до 8 ч','не более 8 часов','за 8 часов']:
            self.assertEqual(extract_rules(text)['max_hours'],8)

    def test_relevance(self):
        row=dict(tags='Puzzle;Co-op',genres='Indie',hours='12',platforms='PC;Switch',coop='1')
        for rule in ['puzzle|головоломки','!shooter|fps','coop','h12','Switch']:
            self.assertTrue(check(row,rule))
        for rule in ['h11','Xbox','shooter','!puzzle']:
            self.assertFalse(check(row,rule))

