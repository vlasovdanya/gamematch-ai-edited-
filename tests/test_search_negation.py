import unittest

from gamematch.lexicon import matched_concepts, negated_words


class SearchNegationTests(unittest.TestCase):
    def test_no_horror_is_extracted_as_exclusion(self):
        words = negated_words("Хочу приключение без хоррора")
        self.assertIn("horror", words)

    def test_no_shooting_is_extracted_as_exclusion(self):
        words = negated_words("Нужна игра без стрельбы")
        self.assertIn("shooter", words)
        self.assertIn("gunplay", words)

    def test_positive_shooting_is_not_exclusion(self):
        self.assertEqual(negated_words("Хочу шутер со стрельбой"), [])

    def test_shooting_is_a_search_concept(self):
        self.assertTrue(matched_concepts("игра со стрельбой"))


if __name__ == "__main__":
    unittest.main()
