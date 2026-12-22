import json
import unittest
from unittest.mock import patch
from dataclasses import replace
from gamematch.llm import OllamaLLM
from gamematch.config import get_settings
from gamematch.explain import guard
from gamematch.data import load_games
from evaluation.local_eval import summarize, reference, METRICS


class LocalTests(unittest.TestCase):
    def test_unreachable(self):
        with patch.object(OllamaLLM,'request',side_effect=ConnectionError("offline")):
            llm=OllamaLLM(replace(get_settings(),force_offline=False))
            self.assertFalse(llm.available)
            self.assertIsNone(llm.json('s','u'))

    def test_truncated(self):
        with patch.object(OllamaLLM,'request',side_effect=[{},dict(done=True,done_reason='length')]):
            llm=OllamaLLM(replace(get_settings(),force_offline=False))
            self.assertIsNone(llm.json('s','u'))

    def test_invalid_or_missing_scores(self):
        row=dict(scores={},all_llm=False,precision_at_5=0)
        self.assertIsNone(summarize([row],1)['ragas_mean'])
        row['scores']={k:float('nan') for k in METRICS}
        self.assertFalse(summarize([row],1)['ragas_complete'])
        row['scores']={k:0.25 for k in METRICS}
        self.assertFalse(summarize([row],2)['ragas_complete'])
        self.assertEqual(summarize([row],1)['full_llm'],0)

    def test_alias_guard(self):
        game=load_games(get_settings().data_path)[0]
        names={'путешествие':'journey'}
        self.assertTrue(guard('Космическое путешествие в стиле ретро.',game,'',names,set()))
        self.assertFalse(guard('В игре «Путешествие» можно гулять.',game,'',names,set()))

    def test_ground_truth(self):
        text=reference({'criteria':'PC;coop;!horror;h12;free;~Portal 2'})
        for value in ['PC','кооператив','horror','12','Бесплатная','Portal 2']:
            self.assertIn(value,text)
