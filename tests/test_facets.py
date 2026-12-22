import unittest

from gamematch.facets import facets
from gamematch.ranking import rank
from gamematch.profile import Profile
from gamematch.catalog import Candidate
from gamematch.data import Game


def candidate(gid,tags,sim):
    return Candidate(Game(gid,gid,(),2020,(),tags,("PC",),"medium","low",8,False,85,""),sim)


class FacetTests(unittest.TestCase):
    def test_phrase_is_not_two_tags(self):
        self.assertEqual(len(facets("открытый мир и стелс")),2)

    def test_negation(self):
        self.assertFalse(any("horror" in g for g in facets("стелс без хоррора")))

    def test_complete_match_beats_similarity(self):
        a = candidate("a",("RPG",),1)
        b = candidate("b",("RPG","Open World","Stealth"),.15)
        result = rank([a,b],Profile(notes=["ролевая, открытый мир и стелс"]))
        self.assertEqual(result[0].game.id,"b")
        self.assertEqual(result[0].game.tags,b.game.tags)

    def test_reference_not_lost_before_sort(self):
        ref = candidate("ref",("Puzzle","Stealth"),.5).game
        pool = [candidate(str(i),("Atmospheric",),1) for i in range(300)]
        pool.append(candidate("match",("Puzzle","Stealth"),.2))
        for c in pool:
            c.references = (ref,)
        self.assertEqual(rank(pool,Profile(notes=["атмосферная"]))[0].game.id,"match")


    def test_explicit_tags_across_languages(self):
        a = candidate("a",("шутер",),1)
        b = candidate("b",("Shooter","Story Rich","Sci-fi"),.05)
        query = Profile(notes=["С тегами: шутер, история, фантастика","ПК"])
        self.assertEqual(rank([a,b],query)[0].game.id,"b")
