from __future__ import annotations

HARD = {"difficult", "souls-like", "soulslike", "hardcore", "roguelite", "roguelike", "punishing difficulty", "precision platformer"}
EASY = {"relaxing", "casual", "cozy", "family friendly", "wholesome", "cute", "colorful", "idler"}
ADULT = {"sexual content", "nudity", "hentai", "nsfw", "mature"}


HOURS_BY_TAG = [
    ("massively multiplayer", 100), ("moba", 100), ("battle royale", 100), ("esports", 100), ("mmorpg", 100),
    ("4x", 60), ("grand strategy", 60), ("colony sim", 50), ("jrpg", 45), ("crpg", 45), ("city builder", 40),
    ("survival", 40), ("open world", 40), ("rpg", 30), ("sports", 30), ("souls-like", 25), ("strategy", 25),
    ("roguelike", 20), ("roguelite", 20), ("racing", 20), ("simulation", 20), ("metroidvania", 12),
    ("story rich", 12), ("visual novel", 10), ("rhythm", 8), ("platformer", 8), ("puzzle", 6), ("horror", 6),
    ("casual", 5), ("arcade", 5), ("walking simulator", 3),
]


def estimate_hours(tags: list[str], genres: list[str]) -> float:

    low = {t.lower() for t in (*tags, *genres)}
    for key, hours in HOURS_BY_TAG:
        if key in low:
            return float(hours)
    return 10.0


def difficulty_from_tags(tags: list[str]) -> str:
    low = {t.lower() for t in tags}
    return "hard" if low & HARD else "easy" if low & EASY else "medium"


def platform_family(name: str) -> str | None:

    n = name.lower()
    if "playstation" in n or n in {"ps4", "ps5", "psp", "ps vita"}:
        return "PlayStation"
    if "xbox" in n:
        return "Xbox"
    if "switch" in n:
        return "Switch"
    if n in {"ios", "android"} or "android" in n:
        return "Mobile"
    if n in {"pc", "macos", "linux", "web"} or "windows" in n or "mac" in n:
        return "PC"
    return None
