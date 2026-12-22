from __future__ import annotations

import json
import logging
import re
import time


from .config import Settings

log = logging.getLogger(__name__)


def parse_json(text: str) -> dict | None:
    if not text:
        return None
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


class LLM:
    COOLDOWN = 300

    def __init__(self, settings: Settings):
        self._chat = None
        self._down_until = 0.0
        if settings.llm_enabled:
            try:
                from langchain_openai import ChatOpenAI

                kwargs = {"base_url": settings.llm_base_url} if settings.llm_base_url else {}
                chat = ChatOpenAI(
                    model=settings.llm_model, temperature=0, api_key=settings.llm_api_key,
                    timeout=25, max_retries=0, **kwargs,
                )
                try:
                    chat = chat.bind(response_format={"type": "json_object"})
                except Exception:
                    pass
                self._chat = chat
            except Exception as exc:
                log.warning("LLM недоступен (%s), работаю по правилам", exc)

    @property
    def available(self) -> bool:
        return self._chat is not None and time.time() >= self._down_until

    def json(self, system: str, user: str) -> dict | None:

        if not self.available:
            return None
        try:
            from langchain_core.messages import HumanMessage, SystemMessage

            msg = self._chat.invoke([SystemMessage(content=system), HumanMessage(content=user)])
            return parse_json(getattr(msg, "content", "") or "")
        except Exception as exc:
            self._down_until = time.time() + self.COOLDOWN
            log.warning("Ошибка вызова LLM (%s: %s). Работаю по правилам %d с", type(exc).__name__, str(exc)[:200], self.COOLDOWN)
            return None


class NullLLM:


    available = False

    def json(self, system: str, user: str) -> dict | None:
        return None

class OllamaLLM(LLM):

    def __init__(self, settings: Settings):
        self.url = "http://localhost:11434/api/generate"
        self.model = settings.llm_model if settings.llm_model != "gpt-4o-mini" else "llama3"
        self._available = True
        if settings.force_offline:
            self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def json(self, system: str, user: str) -> dict | None:
        if not self.available:
            return None
        prompt = f"System: {system}\nUser: {user}\nOutput JSON only:"
        try:
            import requests
            response = requests.post(self.url, json={
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "format": "json"
            }, timeout=30)
            response.raise_for_status()
            return parse_json(response.json().get("response", ""))
        except Exception as exc:
            log.warning("Ошибка вызова Ollama: %s", exc)
            return None
