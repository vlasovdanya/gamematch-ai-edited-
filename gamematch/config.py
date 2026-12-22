from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception:
    pass


def _default_data() -> Path:

    big = ROOT / "data" / "games_steam.csv"
    return big if big.exists() else ROOT / "data" / "games.csv"


def _flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    data_path: Path
    cache_dir: Path
    openai_api_key: str | None
    llm_model: str
    embed_model: str
    force_offline: bool
    llm_provider: str = "openai"
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    top_k: int = 5
    candidates: int = 200
    max_questions: int = 3


    clarify_mode: str = "auto"

    @property
    def llm_enabled(self) -> bool:

        return bool(self.llm_api_key) and not self.force_offline

    @property
    def use_openai(self) -> bool:

        return bool(self.openai_api_key) and not self.force_offline


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        data_path=Path(os.getenv("GAMEMATCH_DATA") or _default_data()),
        cache_dir=Path(os.getenv("GAMEMATCH_CACHE", ROOT / ".cache")),
        openai_api_key=os.getenv("OPENAI_API_KEY") or None,
        llm_model=os.getenv("GAMEMATCH_LLM_MODEL", "gpt-4o-mini"),
        embed_model=os.getenv("GAMEMATCH_EMBED_MODEL", "text-embedding-3-small"),
        force_offline=_flag("GAMEMATCH_OFFLINE"),
        llm_provider=os.getenv("GAMEMATCH_LLM_PROVIDER", "openai"),
        llm_api_key=os.getenv("GAMEMATCH_LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or None,
        llm_base_url=os.getenv("GAMEMATCH_LLM_BASE_URL") or None,
        clarify_mode=os.getenv("GAMEMATCH_CLARIFY", "auto").strip().lower(),
    )
