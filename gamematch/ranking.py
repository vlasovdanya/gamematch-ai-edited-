from __future__ import annotations

import re
from dataclasses import dataclass, field

from .catalog import Candidate
from .facets import EQUIV, features, facets
from .data import DIFFICULTY_ORDER, PRICE_ORDER
from .profile import Profile
from .text import expanded_stems, stems

@dataclass
class Ranked:
    game: object
    score: float
    sim: float
    reasons: list[str] = field(default_factory=list)


def _excluded(g, words: list[str]) -> bool:
    feats = " | ".join((*g.tags, *g.genres)).lower()
    return any(w in feats for w in words if len(w) >= 4 or w in {"rpg", "fps", "mmo"})


def _passes(c: Candidate, p: Profile, max_hours: float | None, active: set[str]) -> bool:
    g = c.game
    if p.exclude and _excluded(g, p.exclude):
        return False
    if "platform" in active and p.platform and p.platform not in g.platforms:
        return False
    if "budget" in active and p.budget and (g.price_tier == "unknown" or PRICE_ORDER[g.price_tier] > PRICE_ORDER[p.budget]):
        return False
    if "coop" in active and p.coop is True and not g.coop:
        return False
    if "hours" in active and max_hours is not None and g.hours > max_hours:
        return False
    return True


def effective_max_hours(p: Profile, catalog_games: dict) -> float | None:

    if p.max_hours is not None:
        return p.max_hours
    if p.shorter:
        refs = [catalog_games[i].hours for i in p.ref_ids if i in catalog_games]
        return round(min(refs) * 0.75, 1) if refs else 10.0
    return None


def apply_filters(cands: list[Candidate], p: Profile, max_hours: float | None, need: int) -> tuple[list[Candidate], list[str]]:


    active = {"platform", "budget", "coop", "hours"}
    relaxed: list[str] = []
    result = [c for c in cands if _passes(c, p, max_hours, active)]
    for name, label in (("hours", "длительность"), ("coop", "кооператив"), ("budget", "бюджет"), ("platform", "платформа")):
        if len(result) >= need:
            break
        is_set = {"hours": max_hours is not None, "coop": p.coop is True, "budget": p.budget is not None, "platform": p.platform is not None}[name]
        if not is_set:
            continue
        active.discard(name)
        relaxed.append(label)
        result = [c for c in cands if _passes(c, p, max_hours, active)]
    return result, relaxed


def _pref_score(game, p: Profile) -> float:
    if p.difficulty is None:
        return 0.5
    gap = abs(DIFFICULTY_ORDER[game.difficulty] - DIFFICULTY_ORDER[p.difficulty])
    return {0: 1.0, 1: 0.4}.get(gap, 0.0)


def tag_overlap(game, query_stems: set[str]) -> float:

    hit = sum(1 for feat in {*game.tags, *game.genres} if any(s in query_stems for s in stems(feat)))
    return min(1.0, hit / 2)


def rank(cands: list[Candidate], p: Profile, k: int = 5) -> list[Ranked]:
    if not cands:
        return []
    query = p.query_text()

    intent = query.lower()
    for example in cands[0].references:
        intent = intent.replace(example.title.lower(), "")
    groups = facets(intent)
    refs = [features(g) for g in cands[0].references]

    tokens = re.findall(r"[\w-]+", query.lower())
    literal = {" ".join(tokens[i:i+n]) for n in (1,2,3) for i in range(len(tokens)-n+1)}
    if p.coop:
        literal.add("кооператив" if re.search("[а-я]",query.lower()) else "co-op")
    for g in cands[0].references:
        literal.update(t.lower() for t in g.tags)

    if refs and p.difficulty and re.search(r"проще|легче|сложнее|труднее|easier|harder",intent):
        preferred = [c for c in cands if c.game.difficulty == p.difficulty]
        if len(preferred) >= k:
            cands = preferred

    label_pattern = re.compile(r"(?:тег(?:ами|и|ом)?|tags?)\s*:\s*(.+)", re.I)
    labels = set()
    for note in p.notes:
        explicit = label_pattern.search(note)
        if explicit:
            labels.update(part.strip().lower() for part in re.split(r"[,;]", explicit[1]) if part.strip())
    if labels and not refs:


        listed = [EQUIV.get(part, frozenset([part])) for part in sorted(labels)]
        additional = [g for note in p.notes if not label_pattern.search(note) for g in facets(note)]
        groups = tuple(dict.fromkeys(listed + additional))


    def primary_tags(game):
        tags = game.tags
        if tags and tags[0].isascii() and any(not t.isascii() for t in tags):
            return tuple(t for t in tags if t.isascii())
        return tags

    priorities = []
    for example in cands[0].references:
        ordered = list(primary_tags(example)) != sorted(primary_tags(example), key=str.lower)
        priorities.append({t.lower(): 1 / (1 + i*.4) if ordered else 1.0
                           for i,t in enumerate(primary_tags(example))})
    native_refs = [({t.lower() for t in g.tags + g.genres},len(g.tags)+len(g.genres))
                   for g in cands[0].references]

    def match(c):
        f = features(c.game)
        count = sum(not f.isdisjoint(group) for group in groups)
        overlap = max((len(f & r) / max(len(r), 1) for r in refs), default=0)
        exact = sum(t.lower() in literal for t in set(c.game.tags + c.game.genres))
        native = {t.lower() for t in c.game.tags + c.game.genres}
        hit = bool(labels & native)
        if refs:

            native_sim = max(len(native & tags) / max(1, size) for tags, size in native_refs)
            core = max(sum(weight for tag, weight in weights.items() if tag in f) /
                       max(1,sum(weights.values())) for weights in priorities)
            overlap = .25 * native_sim + .30 * overlap + .45 * core
            count = .22 * count / max(1,len(groups)) + 2.2 * overlap
        complete = labels and not refs and count == len(groups)
        tier = 2 if complete else int(hit)
        return count + tier * (len(groups)+1), exact, overlap


    pool = [(match(c), c) for c in cands]
    pool.sort(key=lambda x: (x[0][0], x[0][1], x[0][2] + x[1].sim), reverse=True)
    pool = pool[:max(250, k)]
    q_stems = set(expanded_stems(query))
    sims = [c.sim for _, c in pool]
    lo, hi = min(sims), max(sims)
    ranked = []
    for (count, exact, overlap), c in pool:
        g = c.game
        sim = (c.sim - lo) / (hi - lo or 1)
        quality = (0.75 * g.rating + 0.25 * g.popularity) / 100
        tie = .38 * sim + .22 * quality + .20 * _pref_score(g,p) + .20 * tag_overlap(g,q_stems)
        if refs:
            tie = .35 * tie + .65 * overlap

        score = (count + .65 * min(exact, 3)/3 + .35 * tie) / ((3.5 if refs else len(groups) + 1) * (3 if labels else 1))
        ranked.append(Ranked(g, score, c.sim))
    ranked.sort(key=lambda r: r.score, reverse=True)
    return ranked[:k]
