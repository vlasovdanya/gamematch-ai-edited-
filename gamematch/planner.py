from __future__ import annotations

import re
from typing import Any

from .lexicon import expand_query, negated_words

PLAN_SYSTEM = (
    "Ты — модуль понимания запросов поисковой системы по видеоиграм (все платформы). Пользователь пишет свободно, "
    "на любом языке, иногда расплывчато или с юмором. Верни ТОЛЬКО JSON с ключами:\n"
    '"intent": "search" (подбор игр) | "game_info" (вопрос про конкретную игру) | "compare" (сравнить игры) | '
    '"chat" (приветствие, вопрос не про игры, вопрос о тебе);\n'
    '"reply": короткий дружелюбный ответ по-русски — ТОЛЬКО для intent=chat, иначе null;\n'
    '"games": названия игр, которые упомянуты (для game_info/compare — о ком вопрос, для search — «как X»), по-английски как в Steam;\n'
    '"include_tags": до 10 тегов ИЗ СПИСКА ниже, которые описывают желаемое (жанр, настроение, сеттинг, режим);\n'
    '"exclude_tags": теги ИЗ СПИСКА, которых пользователь НЕ хочет;\n'
    '"platform": "PC"|"PlayStation"|"Xbox"|"Switch"|"Mobile"|null; "difficulty": "easy"|"medium"|"hard"|null; '
    '"budget": "free"|"low"|"mid"|"high"|null; "coop": true|false|null; "max_hours": число|null; "shorter": true|false;\n'
    '"query_en": 1–2 предложения по-английски: какая игра идеально подойдёт (для семантического поиска), '
    "с учётом ВСЕГО диалога; пустая строка, если intent не search.\n"
    "Учитывай историю: «а попроще», «не про зомби», «что-нибудь ещё» относятся к предыдущему подбору. "
    "Ничего не выдумывай: если чего-то нет в сообщении — null или пустой список.\n"
    "Допустимые теги: {vocab}\n"
    "Правило выбора intent. Любое желание найти игру по признакам, жанру, настроению или образцу — search. "
    "Например, «люблю хорроры», «нужна гонка», «хочу игру про море», «ещё короче» — search. "
    "game_info допустим только при явном названии одной конкретной игры в games и вопросе о ней. "
    "compare требует минимум двух явных названий. Если games пуст и речь о предпочтениях, верни search."

)

GREETING = re.compile(r"^\s*(привет|здравствуй|здарова|хай|добрый\s+(день|вечер|утро)|hello|hi|hey|салют)\b[\s!.,?]*$", re.I)
THANKS = re.compile(r"^\s*(спасибо|благодарю|спс|thanks|thank you|круто|класс|отлично)\b[\s!.,?]*$", re.I)
HELP = re.compile(r"(что\s+ты\s+(умеешь|можешь)|как\s+(тобой\s+)?пользоваться|помощь|help|кто\s+ты)", re.I)
INFO = re.compile(r"(?:расскажи|опиши|что\s+(?:за\s+игра|такое)|инфо|информация|подробнее|о\s+чём|про\s+что)\s*(?:мне\s+)?(?:про|об|о|об\s+игре|игру)?\s*[:\-]?\s*(.{2,60}?)\s*[?!.]*$", re.I)
COMPARE = re.compile(r"(?:сравни|compare)\s+(.{2,40}?)\s+(?:и|с|vs\.?|или|and|versus)\s+(.{2,40}?)\s*[?!.]*$|^(.{2,40}?)\s+(?:vs\.?|versus)\s+(.{2,40}?)\s*[?!.]*$", re.I)

HELP_TEXT = (
    "Я помогаю подобрать видеоигры на любые платформы — ПК, PlayStation, Xbox, Switch и телефоны. Опишите, что хочется, "
    "как вам удобно: жанр, настроение, с кем играете, на что похоже, что не нравится. Например: «что-то уютное на вечер, "
    "но без стрельбы», «как Hades, только попроще», «страшная игра для двоих на PS5». Можно спросить про конкретную игру "
    "(«расскажи про Hades»), сравнить две («сравни Hades и Dead Cells») или попросить «ещё варианты»."
)


def rule_intent(text: str, find_title) -> dict[str, Any] | None:

    t = text.strip()
    if GREETING.match(t):
        return {"intent": "chat", "reply": "Привет! Расскажите, какую игру ищете — по-своему, как другу. " + "Например: «что-нибудь уютное и несложное на вечер» или «как Hollow Knight, но короче»."}
    if THANKS.match(t) and len(t.split()) <= 4:
        return {"intent": "chat", "reply": "Пожалуйста! Если хочется ещё варианты — просто напишите «ещё» или опишите, что поменять."}
    if HELP.search(t) and len(t.split()) <= 8:
        return {"intent": "chat", "reply": HELP_TEXT}
    m = COMPARE.search(t)
    if m:
        a, b = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        ga, gb = find_title(a.strip()), find_title(b.strip())
        if ga and gb and ga.id != gb.id:
            return {"intent": "compare", "games": [ga, gb]}
    m = INFO.search(t)
    if m:
        game = find_title(m.group(1).strip())
        if game:
            return {"intent": "game_info", "games": [game]}
    return None



def normalize_plan_intent(plan: dict[str, Any], text: str, find_titles) -> dict[str, Any]:
    """Prevent preference queries from being misrouted to game-info/compare."""
    out = dict(plan)
    kind = out.get("intent")
    if kind == "chat":
        search_cues = bool(re.search(
            r"(?:подбери|посоветуй|порекомендуй|ищу|хочу\s+(?:игру|во\s+что)|нужна\s+игра|какую\s+игру|recommend|looking\s+for\s+a\s+game|want\s+to\s+play)",
            text, re.I
        ))
        has_search_payload = any(out.get(key) for key in (
            "games", "include_tags", "exclude_tags", "query_en", "platform",
            "difficulty", "budget", "coop", "max_hours"
        ))
        if search_cues or has_search_payload:
            out["intent"] = "search"
            out["reply"] = None
        return out
    if kind not in {"game_info", "compare"}:
        return out

    titles = find_titles(text) or []
    unique_titles = {getattr(game, "id", str(game)) for game in titles}
    explicit_info = bool(re.search(
        r"(?:расскажи|опиши|что\s+(?:за\s+игра|такое)|инфо|информация|подробнее|о\s+чём|про\s+что|tell\s+me\s+about|what\s+is)\b",
        text, re.I
    ))
    explicit_compare = bool(re.search(
        r"(?:сравни|сравнить|compare|\bvs\.?\b|versus)", text, re.I
    ))

    explicit_unknown_info = bool(re.search(
        r"(?:что\s+за\s+игра|что\s+такое|информация\s+об\s+игре|расскажи\s+про\s+игру)\b",
        text, re.I
    ))
    valid_info = kind == "game_info" and explicit_info and (
        len(unique_titles) == 1 or (not unique_titles and explicit_unknown_info)
    )
    valid_compare = kind == "compare" and explicit_compare and len(unique_titles) >= 2
    if not (valid_info or valid_compare):
        out["intent"] = "search"
        out["games"] = []
        out["reply"] = None
    elif titles:
        # Trust titles actually found in the user's message, not model-invented names.
        out["games"] = [game.title for game in titles[:3 if valid_compare else 1]]
    return out


def filter_plan_tags(plan: dict[str, Any], context: str, all_tags: dict[str, str]) -> dict[str, Any]:
    """Keep model-selected tags only when the conversation contains a matching concept."""
    out = dict(plan)
    expanded = expand_query(context).lower().replace("_", " ")
    normalized_expanded = re.sub(r"[^a-zа-яё0-9]+", " ", expanded).strip()
    negative_expanded = " ".join(negated_words(context)).lower()
    normalized_negative = re.sub(r"[^a-zа-яё0-9]+", " ", negative_expanded).strip()
    negative_words = set(re.findall(r"[a-zа-яё0-9]+", normalized_negative))
    for key, source in (("include_tags", normalized_expanded), ("exclude_tags", normalized_negative)):
        source_words = set(re.findall(r"[a-zа-яё0-9]+", source))
        values = out.get(key)
        if not isinstance(values, list):
            continue
        kept = []
        for value in values:
            if not isinstance(value, str):
                continue
            canonical = all_tags.get(value.strip().lower())
            if not canonical:
                continue
            tag_words = set(re.findall(r"[a-zа-яё0-9]+", canonical.lower().replace("-", " ")))
            meaningful = {word for word in tag_words if len(word) >= 3}
            # A negated preference must never survive as a positive include tag.
            if key == "include_tags" and meaningful.intersection(negative_words):
                continue
            normalized_tag = re.sub(r"[^a-zа-яё0-9]+", " ", canonical.lower()).strip()
            if normalized_tag and (normalized_tag in source or (meaningful and meaningful.intersection(source_words))):
                kept.append(canonical)
        out[key] = list(dict.fromkeys(kept))[:10]
    return out


def clean_plan(data: dict | None, all_tags: dict[str, str]) -> dict[str, Any]:

    if not isinstance(data, dict):
        return {}
    out: dict[str, Any] = {}
    intent = data.get("intent")
    if isinstance(intent,str) and intent in {"search", "game_info", "compare", "chat"}:
        out["intent"] = intent
    if isinstance(data.get("reply"), str) and data["reply"].strip():
        out["reply"] = data["reply"].strip()[:1200]
    for key in ("include_tags", "exclude_tags"):
        tags = data.get(key)
        if isinstance(tags, list):
            out[key] = list(dict.fromkeys(all_tags[x.strip().lower()] for x in tags if isinstance(x, str) and x.strip().lower() in all_tags))[:10]
    games = data.get("games")
    if isinstance(games, list):
        out["games"] = [g.strip() for g in games if isinstance(g, str) and 2 <= len(g.strip()) <= 80][:3]
    if isinstance(data.get("query_en"), str):
        out["query_en"] = data["query_en"].strip()[:400]
    allowed = {"platform": {"PC", "PlayStation", "Xbox", "Switch", "Mobile"}, "difficulty": {"easy", "medium", "hard"},
               "budget": {"free", "low", "mid", "high"}}
    for key, values in allowed.items():
        if isinstance(data.get(key),str) and data.get(key) in values:
            out[key] = data[key]
    if isinstance(data.get("coop"), bool):
        out["coop"] = data["coop"]
    mh = data.get("max_hours")
    if isinstance(mh, (int, float)) and not isinstance(mh, bool) and 0 < mh < 1000:
        out["max_hours"] = float(mh)
    if data.get("shorter") is True:
        out["shorter"] = True
    return out
