from __future__ import annotations

import json
import re

from .data import DIFFICULTY_LABEL, Game
from .llm import LLM
from .ranking import Ranked
from .text import expanded_stems, norm_title, stems

_SERVICE_FIELDS = {"steam_appid", "popularity", "image", "cover_url", "store_url", "covers", "details", "id"}

_TAG_RU = {
    "action": "экшен", "adventure": "приключения", "rpg": "ролевая игра",
    "strategy": "стратегия", "indie": "независимая игра", "simulation": "симулятор",
    "casual": "казуальная игра", "puzzle": "головоломки", "platformer": "платформер",
    "horror": "ужасы", "survival": "выживание", "open world": "открытый мир",
    "story rich": "насыщенный сюжет", "atmospheric": "атмосферная", "co-op": "кооператив",
    "online co-op": "сетевой кооператив", "local co-op": "локальный кооператив",
    "singleplayer": "одиночная игра", "multiplayer": "многопользовательская игра",
    "first-person": "от первого лица", "third person": "от третьего лица",
    "rogue-like": "рогалик", "roguelike": "рогалик", "roguelite": "рогалик",
    "metroidvania": "метроидвания", "souls-like": "соулс-лайк",
    "turn-based": "пошаговые бои", "deckbuilding": "создание колоды",
    "visual novel": "визуальная новелла", "city builder": "строительство города",
    "sandbox": "песочница", "stealth": "скрытность", "racing": "гонки",
    "sports": "спорт", "fighting": "файтинги", "point & click": "квест",
    "anime": "аниме", "fantasy": "фэнтези", "dark fantasy": "тёмное фэнтези",
    "sci-fi": "научная фантастика", "pixel graphics": "пиксельная графика",
    "choices matter": "значимые решения", "female protagonist": "главная героиня",
    "great soundtrack": "хороший саундтрек", "4x": "глобальная стратегия",
    "4x strategy": "глобальная стратегия", "grand strategy": "глобальная стратегия",
    "turn-based strategy": "пошаговая стратегия",
    "real time strategy": "стратегия в реальном времени",
    "real-time strategy": "стратегия в реальном времени",
}


def _russian_features(values) -> list[str]:
    result = []
    for value in values:
        key = str(value).strip().lower()
        translated = _TAG_RU.get(key)
        if translated is None and re.search(r"[а-яё]", key, re.I) and not re.search(r"[a-z]", key, re.I):
            translated = key
        if translated and translated not in result:
            result.append(translated)
    return result


def _quality_game_facts(game: Game) -> dict:
    """Give Quality Agent only localized, catalog-backed genre and tag facts."""
    return {
        "id": game.id,
        "genres": _russian_features(game.genres),
        "tags": _russian_features(game.tags),
    }


SYSTEM = (
    "Ты консультант по видеоиграм и Quality Agent Ангелины. Тебе дан запрос игрока и JSON с играми из базы. "
    "Поля genres и tags уже переведены на русский язык; используй только эти значения как факты. "
    "Для КАЖДОЙ игры напиши одно короткое предложение по-русски о совпадении её тегов с запросом. "
    "Не пиши названия игр, идентификаторы, цифры и английские слова. Не копируй английские слова из запроса. "
    "Используй ТОЛЬКО факты из JSON. Не упоминай другие игры и не придумывай факты. "
    'Верни JSON вида {"explanations": {"<id игры>": "<текст>"}}.'
)


def matched_features(game: Game, query: str) -> list[str]:

    q = set(expanded_stems(query))
    found = []
    for feat in (*game.tags, *game.genres):
        if any(s in q for s in stems(feat)) and feat.lower() not in {f.lower() for f in found}:
            found.append(feat.lower())
    return found[:3]


def shared_with(game: Game, ref: Game) -> list[str]:

    ref_feats = {f.lower() for f in (*ref.tags, *ref.genres)}
    out: list[str] = []
    for f in (*game.tags, *game.genres):
        if f.lower() in ref_feats and f.lower() not in out:
            out.append(f.lower())
    return out


def template_explanation(game: Game, query: str, refs: list[Game]) -> str:
    features = _russian_features(matched_features(game, query))
    genres = _russian_features(game.genres)
    if features:
        parts = ["Подходит по запросу: " + ", ".join(features[:3]) + "."]
    else:
        parts = ["Может подойти по сочетанию игровых особенностей."]
    if genres:
        parts.append("Жанры: " + ", ".join(genres[:3]) + ".")
    parts.append(f"Примерно {game.hours:g} ч, сложность — {DIFFICULTY_LABEL[game.difficulty]}.")
    return " ".join(parts)


def guard(text: str, game: Game, query: str, titles: dict[str, str], allowed_titles: set[str]) -> bool:

    if not isinstance(text, str) or not (10 <= len(text) <= 600):
        return False
    if re.search(r"[A-Za-z]", text):
        return False
    low = norm_title(text)
    padded = f" {low} "
    for t_norm, gid in titles.items():
        if len(t_norm) >= 5 and gid != game.id and t_norm not in allowed_titles and f" {t_norm} " in padded:
            if t_norm in {"путешествие","внутри","побег","начало","портал"} and not re.search(r'[«"“]' + re.escape(t_norm) + r'|(?<![а-яА-Я])' + re.escape(t_norm.capitalize()) + r'(?![а-яА-Я])', text):
                continue
            return False

    facts = {k: v for k, v in game.to_dict().items() if k not in _SERVICE_FIELDS}
    known = json.dumps(facts, ensure_ascii=False) + " " + query
    for num in re.findall(r"\d+", text):
        if num not in known:
            return False
    return True


def explain(llm: LLM, ranked: list[Ranked], query: str, refs: list[Game], titles: dict[str, str]) -> tuple[dict[str, str], str]:

    result = {r.game.id: template_explanation(r.game, query, refs) for r in ranked}
    if not llm.available or not ranked:
        return result, "template"

    payload = {
        "query": query,
        "games": [_quality_game_facts(r.game) for r in ranked],
    }
    data = llm.json(SYSTEM, json.dumps(payload, ensure_ascii=False))
    expl = (data or {}).get("explanations") if isinstance(data, dict) else None
    if not isinstance(expl, dict):
        return result, "template"

    allowed = {norm_title(n) for g in refs for n in (g.title, *g.aliases)}
    used = 0
    retry=[]
    for r in ranked:
        text = expl.get(r.game.id)
        if guard(text, r.game, query, titles, allowed):
            result[r.game.id] = text.strip()
            used += 1
        else:
            retry.append(r.game)
    if retry and getattr(llm,"repair_explanations",False):
        failed={g.id for g in retry}
        reduced=dict(query=query,games=[g for g in payload["games"] if g["id"] in failed])
        repair=llm.json(SYSTEM+" Предыдущий текст не прошёл проверку. Сформулируй иначе, без имён, цифр и цитат. Используй только русские жанры и теги из JSON.",json.dumps(reduced,ensure_ascii=False))
        answers=repair.get("explanations") if isinstance(repair,dict) else None
        if isinstance(answers,dict):
            for game in retry:
                text=answers.get(game.id)
                if guard(text,game,query,titles,allowed):
                    result[game.id]=text.strip()
                    used+=1
    source = "llm" if used == len(ranked) else ("mixed" if used else "template")
    return result, source


DESCRIBE_SYSTEM = (
    "Ты консультант по видеоиграм. Напиши по-русски связное описание игры (4–6 предложений, до 900 символов) для человека, "
    "который выбирает, во что играть: о чём игра, как в неё играется, кому подойдёт и что может не понравиться. "
    "Используй ТОЛЬКО факты из JSON (поля description и details могут быть на английском — перескажи смысл). "
    "Не придумывай факты, числа и названия других игр. Верни JSON вида {\"text\": \"<текст>\"}."
)


def describe_game(llm: LLM, game: Game, titles: dict[str, str]) -> tuple[str, str]:

    fallback = game.details or game.description
    if not getattr(llm, "available", False):
        return fallback, "source"
    facts = {k: v for k, v in game.to_dict().items() if k not in {"steam_appid", "popularity", "image", "cover_url", "store_url", "covers", "id"}}
    out = llm.json(DESCRIBE_SYSTEM, json.dumps(facts, ensure_ascii=False))
    text = out.get("text") if isinstance(out, dict) else None
    if isinstance(text, str) and 80 <= len(text) <= 1500:
        padded = f" {norm_title(text)} "
        known = json.dumps(facts, ensure_ascii=False)
        foreign = any(len(t) >= 5 and gid != game.id and f" {t} " in padded for t, gid in titles.items())
        if not foreign and all(n in known for n in re.findall(r"\d+", text)):
            return text, "llm"
    return fallback, "source"
