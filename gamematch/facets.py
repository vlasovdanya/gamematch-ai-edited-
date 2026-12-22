import re
from functools import lru_cache

from .lexicon import matched_concepts, negated_words

GROUPS = """
shooter|шутер|fps
story rich|сюжет|история
sci-fi|фантастика
sports|спорт
puzzle|головоломки|головоломка|загадка
building|строительство
fantasy|фэнтези
anime|аниме
cozy|уютная
difficult|сложная
party game|вечеринка
indie|инди
choices matter|выборы|выбор
metroidvania|метроидвания
meditative|медитативная
mythology|мифология
space|космос
co-op|кооператив|online co-op|local co-op
emotional|эмоциональная
farming sim|ферма|farming
retro|ретро
zombies|зомби
dark|тёмная|мрачная
racing|гонки
strategy|стратегия
platformer|платформер|2d platformer|3d platformer
roguelike|рогалик|roguelite
narrative|нарратив
survival|выживание
open world|открытый мир
sandbox|песочница
multiplayer|мультиплеер
atmospheric|атмосферная
turn-based|пошаговая|turn-based strategy|turn-based combat|turn-based tactics
relaxing|расслабляющая
automation|автоматизация
dialogue|диалоги
souls-like|соулс-лайк
stealth|стелс
funny|юмор|comedy
replay value|повторяемая
tactical|тактика
detective|детектив
card game|карточная
action|экшен
cyberpunk|киберпанк
cats|коты
rpg|ролевая
horror|хоррор|ужасы
exploration|исследование
fast-paced|динамичная
western|вестерн
beautiful|красивая
singleplayer|одиночная
pixel graphics|пиксель-арт
simulation|симулятор
crafting|крафт
adventure|приключение
family friendly|семейная
great soundtrack|саундтрек
war|война
city builder|градостроительный
post-apocalyptic|постапокалипсис
magic|магия
medieval|средневековье
fighting|файтинг
visual novel|визуальная новелла
""".strip().splitlines()
EQUIV = {x: frozenset(line.split('|')) for line in GROUPS for x in line.split('|')}


@lru_cache(maxsize=16000)
def features(game):
    raw = {t.lower() for t in (*game.tags, *game.genres)}
    if game.coop:
        raw.add("кооператив")
    return frozenset(raw.union(*(EQUIV.get(t, ()) for t in raw)))


@lru_cache(maxsize=512)
def facets(query):

    q = query.lower().replace("ё", "е")
    q = re.sub(r"\b(?:несложн\w*|не\s+(?:(?:очень|слишком|особо)\s+)?сложн\w*)", "легкая", q)
    q = re.sub(r"\bгон(?:ок|к(?:а|и|у|е|ой|ам|ах|ами))\b","гонки",q)
    query = q
    banned = set(negated_words(query))
    groups = []
    for line in GROUPS:
        terms = line.split('|')
        if banned.intersection(terms):
            continue
        if any(re.search(r'(?<!\w)' + re.escape(t.replace("ё", "е")) + r'(?!\w)', q) for t in terms):
            groups.append(EQUIV[terms[0]])
    for words in matched_concepts(query):
        if "ферма" in words:
            words = ["ферма", "farming", "farming sim"]
        if "фэнтези" in words and "фэнтез" in q:
            words = ["фэнтези", "fantasy"]
        if any(group.intersection(words) or any(t in " ".join(words) for t in group if " " in t) for group in groups):
            continue
        terms = {w for w in words if w in EQUIV}
        if terms:
            groups.append(frozenset(terms))
    return tuple(groups)

