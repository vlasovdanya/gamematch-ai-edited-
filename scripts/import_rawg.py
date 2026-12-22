from __future__ import annotations

import argparse
import csv
import math
import os
import re
import sys
import time
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gamematch.enrich import difficulty_from_tags, estimate_hours, platform_family

API = "https://api.rawg.io/api"

DEFAULT_PLATFORMS = "4,187,18,186,1,7,3,21"
ORDER = ["PC", "PlayStation", "Xbox", "Switch", "Mobile"]
OUT_FIELDS = ["id", "title", "aliases", "year", "genres", "tags", "platforms", "difficulty", "price_tier",
              "hours", "coop", "rating", "description", "details", "steam_appid", "popularity", "image"]


def norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"\([^)]*\)", " ", text.lower())))


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80]


def fetch_json(url: str, params: dict, retries: int = 4) -> dict:
    import requests
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, timeout=30)
            if r.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            if attempt == retries - 1:
                raise
            print(f"  повтор после ошибки: {exc}", file=sys.stderr)
            time.sleep(2 * (attempt + 1))
    return {}


def families(game: dict) -> list[str]:
    found = {platform_family(p["platform"]["name"]) for p in game.get("platforms") or []}
    return [f for f in ORDER if f in found]


def convert(game: dict, detail: dict | None = None) -> dict | None:
    title = (game.get("name") or "").strip()
    plats = families(game)
    if not title or not plats:
        return None
    tags = [t["name"] for t in game.get("tags") or [] if t.get("language", "eng") == "eng"][:20]
    genres = [g["name"] for g in game.get("genres") or []][:5]
    text = re.sub(r"\s+", " ", (detail or {}).get("description_raw") or "").strip()
    short = (text[:380].rsplit(" ", 1)[0] + "…") if len(text) > 380 else text
    meta, rating = game.get("metacritic"), game.get("rating") or 0
    added = max(int(game.get("added") or 1), 1)
    low = {t.lower() for t in tags}
    return {
        "id": slug(title) or f"rawg-{game['id']}", "title": title, "aliases": "",
        "year": (game.get("released") or "")[:4], "genres": ";".join(genres), "tags": ";".join(t.replace(";", " ") for t in tags),
        "platforms": ";".join(plats), "difficulty": difficulty_from_tags(tags),
        "price_tier": "free" if "free to play" in low else "unknown",
        "hours": float(game.get("playtime") or 0) or estimate_hours(tags, genres),
        "coop": int(any("co-op" in t or t == "coop" for t in low)),
        "rating": round(float(meta) if meta else (rating * 20 or 70.0), 1),
        "description": short or f"{title}: {', '.join(genres + tags[:5])}.",
        "details": text[:1500], "steam_appid": 0,
        "popularity": round(min(100.0, 100 * math.log10(added) / 4.3), 1),
        "image": game.get("background_image") or "",
        "_playtime": float(game.get("playtime") or 0),
    }


def collect(key: str, platforms: str, pages: int, sleep: float) -> list[dict]:
    seen: dict[int, dict] = {}
    for pid in platforms.split(","):
        for page in range(1, pages + 1):
            data = fetch_json(f"{API}/games", {"key": key, "platforms": pid, "page_size": 40, "page": page, "ordering": "-added"})
            for g in data.get("results", []):
                seen.setdefault(g["id"], g)
            print(f"платформа {pid}, страница {page}: всего игр {len(seen)}")
            if not data.get("next"):
                break
            time.sleep(sleep)
    return sorted(seen.values(), key=lambda g: -(g.get("added") or 0))


def merge(base: list[dict], rawg: list[dict]) -> list[dict]:
    by_title = {norm(r["title"]): r for r in base}
    used = {r["id"] for r in base}
    out = list(base)
    for g in rawg:
        key = norm(g["title"])
        if key in by_title:
            row = by_title[key]
            row["platforms"] = ";".join(p for p in ORDER if p in set(row["platforms"].split(";")) | set(g["platforms"].split(";")))
            if g["_playtime"] > 0:
                row["hours"] = g["_playtime"]
            if not row.get("details") and g["details"]:
                row["details"] = g["details"]
            if not row.get("image") and not int(row.get("steam_appid") or 0):
                row["image"] = g["image"]
        else:
            if g["id"] in used:
                g["id"] = f"{g['id']}-{g['year'] or 'x'}"
            used.add(g["id"])
            by_title[key] = g
            out.append(g)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--key", default=os.getenv("RAWG_API_KEY", ""))
    ap.add_argument("--base", default="data/games_steam.csv")
    ap.add_argument("--out", default="data/games_all.csv")
    ap.add_argument("--platforms", default=DEFAULT_PLATFORMS)
    ap.add_argument("--pages", type=int, default=15, help="страниц по 40 игр на платформу")
    ap.add_argument("--details", action="store_true", help="запросить полное описание каждой игры")
    ap.add_argument("--details-limit", type=int, default=3000)
    ap.add_argument("--sleep", type=float, default=0.2)
    args = ap.parse_args()
    if not args.key:
        sys.exit("Укажите ключ: --key ... или переменную RAWG_API_KEY (получить: https://rawg.io/apidocs)")

    games = collect(args.key, args.platforms, args.pages, args.sleep)
    rows = []
    for i, g in enumerate(games):
        detail = None
        if args.details and i < args.details_limit:
            detail = fetch_json(f"{API}/games/{g['id']}", {"key": args.key})
            time.sleep(args.sleep)
            if i % 100 == 0:
                print(f"описания: {i}/{min(len(games), args.details_limit)}")
        row = convert(g, detail)
        if row:
            rows.append(row)
    with open(args.base, encoding="utf-8", newline="") as f:
        base = list(csv.DictReader(f))
    merged = merge(base, rows)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUT_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(merged)
    print(f"Готово: {len(base)} игр было, стало {len(merged)} → {args.out}")


if __name__ == "__main__":
    main()
