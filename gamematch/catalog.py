from __future__ import annotations

import difflib
import logging
import re
from dataclasses import dataclass

import numpy as np

from .config import Settings, get_settings
from .data import Game, file_hash, load_games
from .embeddings import Embedder, LocalEmbedder, get_embedder
from .lexicon import expand_query
from .text import norm_title
from .vectorstore import VectorIndex

log = logging.getLogger(__name__)


@dataclass
class Candidate:
    game: Game
    sim: float
    references: tuple = ()


class Catalog:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.games: list[Game] = load_games(self.settings.data_path)
        self.by_id = {g.id: g for g in self.games}
        self.embedder: Embedder = get_embedder(self.settings)
        self.fallback_reason = ""
        try:
            vectors = self._load_or_embed()
        except Exception as exc:
            vectors = self._fallback_to_local(exc)
        self.index = VectorIndex(vectors)
        self.titles = self._build_title_map()
        counts: dict[str, int] = {}
        self.all_tags: dict[str, str] = {}
        for g in self.games:
            for t in (*g.tags, *g.genres):
                if t and t.isascii():
                    self.all_tags.setdefault(t.lower(), t)
                    counts[t] = counts.get(t, 0) + 1
        self._tag_counts = counts

        self._scan_keys = sorted((t for t in self.titles if len(t) >= 4), key=len, reverse=True)
        log.info("Каталог: %d игр, эмбеддер=%s, индекс=%s", len(self.games), self.embedder.name, self.index.backend)


    def _fallback_to_local(self, exc: Exception) -> np.ndarray:
        log.warning("Эмбеддинги OpenAI недоступны (%s: %s) — перехожу на локальный поиск", type(exc).__name__, str(exc)[:200])
        self.embedder = LocalEmbedder()
        self.fallback_reason = f"{type(exc).__name__}: {str(exc)[:200]}"
        return self.embedder.embed_documents([g.embedding_text() for g in self.games])

    def _load_or_embed(self) -> np.ndarray:
        texts = [g.embedding_text() for g in self.games]
        if isinstance(self.embedder, LocalEmbedder):
            return self.embedder.embed_documents(texts)
        cache = self.settings.cache_dir
        cache.mkdir(parents=True, exist_ok=True)
        key = f"{self.embedder.name}-{file_hash(self.settings.data_path)}".replace("/", "_")
        path = cache / f"emb-{key}.npy"
        if path.exists():
            return np.load(path)
        vectors = self.embedder.embed_documents(texts)
        np.save(path, vectors)
        return vectors


    def _build_title_map(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        for g in self.games:
            for name in (g.title, *g.aliases):
                mapping.setdefault(norm_title(name), g.id)
        return mapping

    def tag_vocab(self, n: int = 180) -> list[str]:

        return [t for t, _ in sorted(self._tag_counts.items(), key=lambda kv: -kv[1])[:n]]

    def find_by_title(self, name: str) -> Game | None:

        q = norm_title(name)
        if len(q) < 3:
            return None
        if q in self.titles:
            return self.by_id[self.titles[q]]

        contained = [t for t in self.titles if len(q) >= 4 and (q in t.split() or f" {q} " in f" {t} ")]
        if contained:
            return self.by_id[self.titles[min(contained, key=len)]]

        pool = [t for t in self.titles if abs(len(t) - len(q)) <= max(3, len(q) // 4) and t[:1] == q[:1]]
        close = difflib.get_close_matches(q, pool, n=1, cutoff=0.82)
        return self.by_id[self.titles[close[0]]] if close else None

    def find_titles_in_text(self, text: str, limit: int = 3) -> list[Game]:




        norm = f" {norm_title(text)} "
        raw_words = re.findall(r"[A-Za-zА-Яа-яЁё0-9']+", text)
        short = len(raw_words) <= 3
        found: list[Game] = []
        for key in self._scan_keys:
            token = f" {key} "
            if token not in norm:
                continue
            if " " not in key:
                capitalized = any(w[:1].isupper() and norm_title(w) == key for w in raw_words[1:])
                if not (capitalized or (short and len(key) >= 5)):
                    continue
            game = self.by_id[self.titles[key]]
            if game not in found:
                found.append(game)
            norm = norm.replace(token, " ", 1)
            if len(found) >= limit:
                break
        return found


    def search(self, query: str, refs: list[Game] | None = None, k: int | None = None) -> list[Candidate]:

        try:
            q = self.embedder.embed_query(expand_query(query))
        except Exception as exc:
            self.index = VectorIndex(self._fallback_to_local(exc))
            q = self.embedder.embed_query(expand_query(query))
        if refs:
            pos = {g.id: i for i, g in enumerate(self.games)}
            ref_vecs = np.stack([self.index.vectors[pos[g.id]] for g in refs])
            q = q + 0.7 * ref_vecs.mean(axis=0)
            q = q / (np.linalg.norm(q) or 1.0)

        scores, idx = self.index.search(q, k or len(self.games))
        return [Candidate(self.games[int(i)], float(s), tuple(refs or ()))
                for s, i in zip(scores, idx) if i >= 0]
