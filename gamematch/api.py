from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from . import __version__
import logging
import threading

from .service import _state, get_agent, is_ready, save_feedback, warm_up

app = FastAPI(title="GameMatch AI", version=__version__)
log = logging.getLogger(__name__)


@app.on_event("startup")
def _startup() -> None:
    threading.Thread(target=warm_up, daemon=True).start()


WEB_DIR = Path(__file__).resolve().parent / "web"
_describe_cache: dict[str, dict] = {}


class ChatIn(BaseModel):
    session_id: str = Field("default", max_length=100)
    message: str = Field(..., min_length=1, max_length=2000)
    platform: Literal["PC", "PlayStation", "Xbox", "Switch", "Mobile", "any"] | None = None

    @field_validator("session_id")
    @classmethod
    def session_id_must_contain_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Идентификатор сессии не должен быть пустым")
        return value

    @field_validator("message")
    @classmethod
    def message_must_contain_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Сообщение не должно быть пустым")
        return value


class SearchIn(BaseModel):
    query: str = Field(..., min_length=2, max_length=1000)
    platform: Literal["PC", "PlayStation", "Xbox", "Switch", "Mobile"] | None = None
    budget: Literal["free", "low", "mid", "high"] | None = None
    difficulty: Literal["easy", "medium", "hard"] | None = None
    coop: bool | None = None
    max_hours: float | None = Field(None, gt=0, allow_inf_nan=False)
    k: int = Field(5, ge=1, le=20)

    @field_validator("query")
    @classmethod
    def query_must_contain_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Поисковый запрос не должен быть пустым")
        return value


class FeedbackIn(BaseModel):
    session_id: str = Field("default", max_length=100)
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field("", max_length=500)

    @field_validator("session_id")
    @classmethod
    def session_id_must_contain_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Идентификатор сессии не должен быть пустым")
        return value


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/metrics", include_in_schema=False)
def metrics() -> FileResponse:
    return FileResponse(WEB_DIR / "metrics.html")


@app.get("/health")
def health() -> dict:
    if not is_ready():
        return {"status": "error" if _state["error"] else "loading", "version": __version__}
    a = get_agent()
    platforms = Counter(p for g in a.catalog.games for p in g.platforms)
    return {
        "status": "ok", "version": __version__, "games": len(a.catalog.games), "platforms": dict(platforms),
        "graph_engine": a.engine, "llm": a.llm.available,
        "embedder": a.catalog.embedder.name, "index": a.catalog.index.backend,
        "embedder_fallback": a.catalog.fallback_reason,
    }


@app.post("/chat")
def chat(body: ChatIn) -> dict:
    try:
        return get_agent().chat(body.session_id, body.message, body.platform).to_dict()
    except Exception as exc:
        log.exception("Ошибка в /chat")
        raise HTTPException(status_code=500, detail="Внутренняя ошибка сервера") from exc


@app.post("/search")
def search(body: SearchIn) -> dict:
    results = get_agent().search(
        body.query, platform=body.platform, budget=body.budget, difficulty=body.difficulty,
        coop=body.coop, max_hours=body.max_hours, k=body.k,
    )
    return {"results": results}


@app.get("/games/{game_id}")
def game(game_id: str) -> dict:
    g = get_agent().catalog.by_id.get(game_id)
    if g is None:
        raise HTTPException(status_code=404, detail="Игра не найдена")
    return g.to_dict()


@app.post("/games/{game_id}/describe")
def describe(game_id: str) -> dict:

    from .explain import describe_game

    a = get_agent()
    g = a.catalog.by_id.get(game_id)
    if g is None:
        raise HTTPException(status_code=404, detail="Игра не найдена")
    if game_id not in _describe_cache:
        text, source = describe_game(a.llm, g, a.catalog.titles)
        _describe_cache[game_id] = {"id": game_id, "text": text, "source": source}
        if len(_describe_cache) > 500:
            _describe_cache.pop(next(iter(_describe_cache)))
    return _describe_cache[game_id]


@app.post("/feedback")
def feedback(body: FeedbackIn) -> dict:
    save_feedback(body.session_id, body.rating, body.comment)
    return {"status": "saved"}


@app.delete("/sessions/{session_id}")
def reset_session(session_id: str) -> dict:
    get_agent().sessions.pop(session_id, None)
    return {"status": "reset"}
