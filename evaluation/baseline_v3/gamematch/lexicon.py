from __future__ import annotations

import re


_CONCEPTS: list[tuple[str, str]] = [

    (r"хоррор|ужас|страшн|жутк|пугающ|пугат|horror|scary|creepy|spooky", "хоррор ужасы horror"),
    (r"рогалик|рогалайк|роглайк|рогалит|rogue-?like|rogue-?lite", "рогалик roguelike roguelite"),
    (r"соулс|souls-?like|боссов|боссы|босс-?файт", "соулс-лайк боссы souls-like"),
    (r"метроидвани|metroidvania", "метроидвания metroidvania платформер"),
    (r"платформер|platformer|прыгат|прыжк", "платформер platformer"),
    (r"пиксел|пиксель|pixel|8-?bit|ретро|retro", "пиксель-арт pixel graphics retro"),
    (r"\bрпг\b|ролевк|ролевая|ролевые|\brpg\b|jrpg", "ролевая rpg"),
    (r"шутер|стрелялк|стрельб|огнестрел|перестрелк|оружи[ея]|\bfps\b|shooter|gunplay|gunfire|firearms|от первого лица", "шутер shooter fps стрельба gunplay gunfire firearms"),
    (r"стратег|strategy|\brts\b", "стратегия strategy"),
    (r"пошагов|turn-?based|ходов", "пошаговая turn-based"),
    (r"тактик|tactic", "тактика tactical"),
    (r"головоломк|пазл|puzzle|логическ|загадк", "головоломка puzzle"),
    (r"симулятор|simulator|simulation|\bsim\b", "симулятор simulation"),
    (r"ферм|farm|огород|симулятор жизни|life sim", "ферма farming симулятор уютная"),
    (r"градостро|city.?build|менеджмент|management|tycoon|экономическ|империю|строить город", "градостроительный city builder management"),
    (r"выжива|survival|крафт|craft", "выживание survival крафт crafting"),
    (r"открыт\w* мир|open.?world|песочниц|sandbox|свобода действий", "открытый мир open world песочница sandbox"),
    (r"гонк|гоночн|racing|автомобил|машинк", "гонки racing"),
    (r"футбол|баскетбол|хоккей|спортивн|\bспорт\b|sports|football|soccer", "спорт sports"),
    (r"файтинг|драк|fighting|мордобой", "файтинг fighting"),
    (r"карточн|колод|deck|card game|ccg", "карточная колода card game deckbuilding"),
    (r"визуальн\w* новелл|visual novel|новелл", "визуальная новелла visual novel"),
    (r"квест|point.?and.?click|point & click", "квест point & click adventure"),
    (r"защит\w* башн|tower defense|\btd\b", "tower defense защита башен"),
    (r"стелс|скрытн|stealth", "стелс stealth"),
    (r"слэшер|hack.?and.?slash|хак энд слэш|рубилов", "слэшер hack and slash"),
    (r"мморпг|\bmmo|онлайн\w* мир", "mmo онлайн"),
    (r"королевск\w* битв|battle royale|батл рояль", "королевская битва battle royale"),
    (r"ритм|rhythm|музыкальн\w* игр", "ритм rhythm музыка"),

    (r"уютн|расслаб|спокойн|cozy|relax|wholesome|медитатив|chill|без стресс", "уютная расслабляющая cozy relaxing"),
    (r"сложн|хардкор|трудн|difficult|hardcore|challeng|испытан", "сложная difficult"),
    (r"сюжет|истори|story|нарратив|narrative|повествован", "сюжет история story rich"),
    (r"эмоциональ|трогательн|грустн|слезу|emotional|touching", "эмоциональная emotional история"),
    (r"атмосфер|atmospher|погруж|immersive", "атмосферная atmospheric"),
    (r"мрачн|темн|готик|dark|gothic|grim", "мрачная тёмная dark"),
    (r"смешн|юмор|комеди|весел|funny|humor|comedy|hilarious|прикольн", "юмор funny comedy"),
    (r"динамичн|быстр|экшен|action|fast-?paced|драйв", "динамичная экшен action fast-paced"),
    (r"красив|визуал|beautiful|stylized|стильн|рисованн|художествен", "красивая beautiful стильная рисованная"),
    (r"музык|саундтрек|soundtrack|music", "музыка саундтрек great soundtrack"),
    (r"кровав|жесток|gore|violent", "кровавая жестокая gore violent"),
    (r"выбор|choices|ветвящ|последствия|вариативн", "выбор choices matter"),
    (r"героин|женск\w* персонаж|female protagonist", "female protagonist"),
    (r"исследован|explor|путешеств|приключен", "исследование exploration приключение adventure"),

    (r"космос|космическ|space|sci-?fi|научн\w* фантаст|фантастик", "космос space sci-fi фантастика"),
    (r"фэнтези|фентези|fantasy|магия|магическ|волшеб|magic|эльф|дракон", "фэнтези fantasy магия"),
    (r"киберпанк|cyberpunk|будущего|футуристич", "киберпанк cyberpunk sci-fi"),
    (r"постапок|post-?apocal|зомби|zombie|апокалипс", "постапокалипсис post-apocalyptic зомби zombies"),
    (r"средневек|рыцар|medieval|knight", "средневековье medieval"),
    (r"аниме|anime", "аниме anime"),
    (r"мифолог|викинг|viking|греческ|mythology", "мифология mythology"),
    (r"детектив|расследован|detective|mystery|нуар|noir", "детектив расследование detective mystery"),
    (r"войн|военн|ww2|wwii|\bwar\b", "война военная war"),
    (r"робот|меха|\bmech|robot", "роботы mechs robots"),

    (r"кооп|co-?op|вдвоем|с друзь|с друг|вместе|мультиплеер|multiplayer|friends|сетев|онлайн", "кооператив co-op multiplayer"),
    (r"одиночн|singleplayer|single-player|в одиночку|\bсоло\b", "одиночная singleplayer"),
    (r"на одном экране|split.?screen|вечеринк|\bparty\b|couch|диван", "локальный кооператив local co-op party"),
    (r"ребенк|ребят|\bдет(?:и|ей|ям|ьми|ях|ский|ская|ское|ские)\b|kids|family|семейн|малыш", "для детей семейная family friendly"),
]

_COMPILED = [(re.compile(p), add) for p, add in _CONCEPTS]
_NEGATION = re.compile(r"(?:^|\s)(?:не|без|нет|никаких)\s+(?:слишком\s+|очень\s+|особо\s+)?$")


def _norm(text: str) -> str:
    return text.lower().replace("ё", "е")


def expansions(text: str) -> list[str]:

    t = _norm(text)
    extra: list[str] = []
    for rx, add in _COMPILED:
        for m in rx.finditer(t):
            if _NEGATION.search(t[max(0, m.start() - 24): m.start()]):
                continue
            extra += [w for w in add.split() if w not in extra and w not in t.split()]
            break
    return extra


def expand_query(text: str) -> str:

    extra = expansions(text)
    return f"{text} {' '.join(extra)}" if extra else text


def matched_concepts(text: str) -> list[list[str]]:


    t = _norm(text)
    found: list[list[str]] = []
    for rx, add in _COMPILED:
        for m in rx.finditer(t):
            if _NEGATION.search(t[max(0, m.start() - 24): m.start()]):
                continue
            found.append(add.split())
            break
    return found


_SHORT_OK = {"rpg", "fps", "mmo", "td", "rts", "4x"}


def concept_coverage(concepts: list[list[str]], feat_text: str, desc_text: str) -> float:

    if not concepts:
        return 0.0
    total = 0.0
    for words in concepts:
        if any(w in feat_text for w in words if len(w) >= 4 or w in _SHORT_OK):
            total += 1.0
        elif any(w in desc_text for w in words if len(w) >= 5):
            total += 0.6
    return total / len(concepts)


def negated_words(text: str) -> list[str]:

    t = _norm(text)
    out: list[str] = []
    for rx, add in _COMPILED:
        for m in rx.finditer(t):
            if _NEGATION.search(t[max(0, m.start() - 24): m.start()]):
                out += [w for w in add.split() if w not in out]
                break
    return out
