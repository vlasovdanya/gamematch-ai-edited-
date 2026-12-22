import unittest
from unittest.mock import patch

from fastapi import HTTPException

from gamematch import api


class ChatApiTests(unittest.TestCase):
    def test_health_does_not_expose_startup_exception(self):
        with patch.object(api, "is_ready", return_value=False), patch.object(
            api, "_state", {"ready": False, "error": "secret database path"}
        ):
            result = api.health()
        self.assertEqual(result["status"], "error")
        self.assertNotIn("error", result)
        self.assertNotIn("secret database path", str(result))

    def test_health_loading_response_is_minimal(self):
        with patch.object(api, "is_ready", return_value=False), patch.object(
            api, "_state", {"ready": False, "error": ""}
        ):
            result = api.health()
        self.assertEqual(result, {"status": "loading", "version": api.__version__})

    def test_search_forwards_validated_filters(self):
        class FakeAgent:
            def search(self, query, **kwargs):
                return [{"query": query, "filters": kwargs}]

        with patch.object(api, "get_agent", return_value=FakeAgent()):
            result = api.search(api.SearchIn(
                query=" cozy puzzle ", platform="PC", budget="free",
                difficulty="easy", coop=False, max_hours=12, k=7,
            ))

        self.assertEqual(result["results"][0]["query"], "cozy puzzle")
        self.assertEqual(result["results"][0]["filters"], {
            "platform": "PC", "budget": "free", "difficulty": "easy",
            "coop": False, "max_hours": 12.0, "k": 7,
        })

    def test_chat_returns_agent_reply(self):
        class FakeAgent:
            def chat(self, session_id, message, platform):
                return type("Reply", (), {"to_dict": lambda self: {"reply": "Готово", "results": []}})()

        with patch.object(api, "get_agent", return_value=FakeAgent()):
            result = api.chat(api.ChatIn(session_id="test", message="Подбери игру"))

        self.assertEqual(result["reply"], "Готово")
        self.assertEqual(result["results"], [])

    def test_chat_does_not_expose_internal_exception(self):
        with patch.object(api, "get_agent", side_effect=RuntimeError("secret internal detail")):
            with self.assertRaises(HTTPException) as caught:
                api.chat(api.ChatIn(session_id="test", message="Подбери игру"))

        self.assertEqual(caught.exception.status_code, 500)
        self.assertEqual(caught.exception.detail, "Внутренняя ошибка сервера")
        self.assertNotIn("secret internal detail", caught.exception.detail)

    def test_chat_rejects_whitespace_only_message(self):
        with self.assertRaises(ValueError):
            api.ChatIn(message="   ", session_id="test")

    def test_search_rejects_whitespace_only_query(self):
        with self.assertRaises(ValueError):
            api.SearchIn(query="   ")

    def test_search_rejects_non_finite_duration(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    api.SearchIn(query="cozy puzzle", max_hours=value)

    def test_search_accepts_finite_positive_duration(self):
        request = api.SearchIn(query="cozy puzzle", max_hours=12.5)
        self.assertEqual(request.max_hours, 12.5)

    def test_search_rejects_non_positive_duration(self):
        for value in (0, -1):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    api.SearchIn(query="cozy puzzle", max_hours=value)

    def test_search_rejects_out_of_range_k(self):
        for value in (0, 21):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    api.SearchIn(query="cozy puzzle", k=value)

    def test_chat_input_limits_are_enforced(self):
        with self.assertRaises(ValueError):
            api.ChatIn(message="", session_id="test")
        with self.assertRaises(ValueError):
            api.ChatIn(message="x" * 2001, session_id="test")


    def test_chat_session_id_is_trimmed(self):
        request = api.ChatIn(session_id="  session-1  ", message="hello")
        self.assertEqual(request.session_id, "session-1")

    def test_chat_rejects_whitespace_only_session_id(self):
        with self.assertRaises(ValueError):
            api.ChatIn(session_id="   ", message="hello")

    def test_feedback_session_id_is_trimmed(self):
        request = api.FeedbackIn(session_id="  session-1  ", rating=5)
        self.assertEqual(request.session_id, "session-1")

    def test_feedback_rejects_whitespace_only_session_id(self):
        with self.assertRaises(ValueError):
            api.FeedbackIn(session_id="   ", rating=5)


if __name__ == "__main__":
    unittest.main()
