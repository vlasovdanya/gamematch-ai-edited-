from __future__ import annotations

import json
import logging
import os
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
    repair_explanations=True
    def __init__(self, settings: Settings):
        self.base = (settings.llm_base_url or "http://127.0.0.1:11434").rstrip("/")
        self.model = settings.llm_model if settings.llm_model != "gpt-4o-mini" else "qwen2.5:3b"
        self._available = False
        self.last_error = ""
        self.last_meta = {}
        if not settings.force_offline:
            self.probe()

    def request(self, route, payload=None, timeout=600):
        from urllib.request import Request, urlopen
        body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
        req = Request(self.base + route, data=body,headers={"Content-Type":"application/json"})
        with urlopen(req, timeout=timeout) as response:
            result = json.load(response)
        if "error" in result:
            raise RuntimeError(result["error"])
        return result

    def probe(self):
        try:
            self.request("/api/show", {"model":self.model},timeout=12)
            self._available = True
            self.last_error = ""
        except Exception as exc:
            self._available = False
            self.last_error = str(exc)[:240]
        return self._available

    @property
    def available(self):
        return self._available

    def json(self,system,user):
        self.last_meta = {}
        if not self.available:
            return None
        try:
            spec = "json"
            if system.startswith("Ты консультант по видеоиграм"):
                ids = [g["id"] for g in json.loads(user)["games"]]
                spec = {"type":"object","properties":{"explanations":{"type":"object",
                        "properties":{gid:{"type":"string","minLength":10,"maxLength":600} for gid in ids},
                        "required":ids,"additionalProperties":False}},
                        "required":["explanations"],"additionalProperties":False}
            elif system.startswith("Ты — Retrieval Agent"):
                spec = {"type":"object","properties":{"queries":{"type":"array","items":{"type":"string","minLength":4,"maxLength":180},
                        "minItems":1,"maxItems":2}}, "required":["queries"],"additionalProperties":False}
            elif system.startswith("Ты — Ranking Agent"):
                ranking_payload = json.loads(user)
                candidate_ids = ranking_payload.get("candidate_ids", [])
                spec = {"type":"object","properties":{"ordered_ids":{"type":"array",
                        "items":{"type":"string","enum":candidate_ids},
                        "minItems":ranking_payload.get("minimum_results", min(5, len(candidate_ids))),
                        "maxItems":len(candidate_ids),"uniqueItems":True}},
                        "required":["ordered_ids"],"additionalProperties":False}
            payload={"model":self.model,"stream":False,
                "messages":[{"role":"system","content":system},{"role":"user","content":user}],
                "format":spec,"options":{"temperature":0,"seed":42,"num_ctx":8192,"num_predict":2048}}
            native=os.getenv("GAMEMATCH_TOOLS")=="1" and system.startswith("Ты — модуль понимания")
            if not native and system.startswith("Ты — модуль понимания"):
                props={"intent":{"type":"string","enum":["search","game_info","compare","chat"]},
                       "query_en":{"type":"string","maxLength":350},"reply":{"type":["string","null"]},
                       "max_hours":{"type":["number","null"]},"shorter":{"type":"boolean"},
                       "coop":{"type":["boolean","null"]}}
                for field,values in (("difficulty",["easy","medium","hard"]),("platform",["PC","Xbox","PlayStation","Switch","Mobile"]),("budget",["free","low","mid","high"])):
                    props[field]={"enum":[*values,None]}
                for key in ("games","include_tags","exclude_tags"):
                    props[key]={"type":"array","items":{"type":"string"},"maxItems":10}
                payload["format"]={"type":"object","properties":props,"required":["intent","query_en","games","include_tags","exclude_tags"],"additionalProperties":False}
            if native:
                payload.pop("format")
                payload["messages"][0]["content"]+=("\nДля подбора вызови search_games с параметрами поиска."
                    " Только для других намерений отвечай JSON без вызова.")
                props={k:{"type":"string"} for k in ("platform","difficulty","budget","query_en")}
                props.update(coop={"type":"boolean"},shorter={"type":"boolean"},max_hours={"type":"number"})
                for key in ("games","include_tags","exclude_tags"):
                    props[key]={"type":"array","items":{"type":"string"}}
                payload["tools"]=[{"type":"function","function":{"name":"search_games",
                    "description":"Найти видеоигры в каталоге по предпочтениям игрока",
                    "parameters":{"type":"object","properties":props,"required":["query_en"],"additionalProperties":False}}}]
            result = self.request("/api/chat",payload)
            self.last_meta = {k:result.get(k) for k in ("model","done","done_reason","prompt_eval_count","eval_count","total_duration")}
            if not result.get("done") or result.get("done_reason")=="length":
                raise ValueError("Incomplete generation")
            calls=result["message"].get("tool_calls")
            if native and calls:
                fn=calls[0]["function"]
                if len(calls)!=1 or fn["name"]!="search_games" or not isinstance(fn["arguments"],dict):
                    raise ValueError("Invalid tool request")
                self.last_meta["tool"]="search_games"
                self.last_error=""
                return {**fn["arguments"],"intent":"search","_native_search":True}
            data = parse_json(result["message"]["content"])
            if not data:
                raise ValueError("Invalid JSON")
            self.last_error = ""
            return data
        except Exception as exc:
            self.last_error = str(exc)[:240]
            log.warning("Ollama: %s", self.last_error)
            return None
