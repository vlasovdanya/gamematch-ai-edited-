import dataclasses
import unittest
from unittest import mock

import tests
from gamematch.catalog import Catalog
from gamematch.config import get_settings
from gamematch.embeddings import Embedder
from gamematch.llm import LLM


class BrokenEmbedder(Embedder):

    name = "broken"

    def embed_documents(self, texts):
        raise ConnectionError("нет сети")

    def embed_query(self, text):
        raise ConnectionError("нет сети")


class ResilienceTest(unittest.TestCase):
    def test_catalog_falls_back_to_local_search_when_embeddings_fail(self):
        with mock.patch("gamematch.catalog.get_embedder", return_value=BrokenEmbedder()):
            catalog = Catalog(get_settings())
        self.assertEqual(catalog.embedder.name, "local-tfidf")
        self.assertIn("нет сети", catalog.fallback_reason)
        self.assertTrue(catalog.search("атмосферный хоррор"))

    def test_query_time_failure_switches_to_local(self):
        catalog = Catalog(get_settings())

        class Dies(BrokenEmbedder):
            pass

        catalog.embedder = Dies()
        self.assertTrue(catalog.search("уютная ферма"))
        self.assertEqual(catalog.embedder.name, "local-tfidf")

    def test_llm_cooldown_after_failure(self):
        settings = dataclasses.replace(get_settings(), llm_api_key="sk-test", force_offline=False)
        llm = LLM(settings)
        if llm._chat is None:
            self.skipTest("langchain-openai не установлен")
        llm._chat = mock.Mock()
        llm._chat.invoke.side_effect = TimeoutError("таймаут")
        self.assertIsNone(llm.json("s", "u"))
        self.assertFalse(llm.available)
        self.assertIsNone(llm.json("s", "u"))
        self.assertEqual(llm._chat.invoke.call_count, 1)


if __name__ == "__main__":
    unittest.main()
