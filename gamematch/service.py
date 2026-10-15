from __future__ import annotations

import logging
import threading
from functools import lru_cache

from .agent import GameMatchAgent

log = logging.getLogger(__name__)
_lock = threading.Lock()
_state = {"ready": False, "error": ""}


@lru_cache(maxsize=1)
def _build() -> GameMatchAgent:
    return GameMatchAgent()


def get_agent() -> GameMatchAgent:
    with _lock:
        agent = _build()
    _state["ready"] = True
    return agent


get_agent.cache_clear = _build.cache_clear


def is_ready() -> bool:
    return _state["ready"]


def warm_up() -> None:

    try:
        get_agent()
        log.info("GameMatch готов к работе")
    except Exception as exc:
        _state["error"] = f"{type(exc).__name__}: {exc}"
        log.exception("Не удалось запустить агента")


def save_feedback(session_id: str, rating: int, comment: str = "") -> None:

    import json
    import time

    from .config import get_settings

    path = get_settings().cache_dir / "feedback.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"ts": int(time.time()), "session_id": session_id, "rating": int(rating), "comment": comment[:500]}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
