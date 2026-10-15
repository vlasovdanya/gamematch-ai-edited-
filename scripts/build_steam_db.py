from __future__ import annotations

import argparse
import csv
import html
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gamematch.enrich import ADULT, difficulty_from_tags, estimate_hours

csv.field_size_limit(sys.maxsize)

OUT_FIELDS = ["id", "title", "aliases", "year", "genres", "tags", "platforms", "difficulty", "price_tier",
              "hours", "coop", "rating", "description", "details", "steam_appid", "popularity", "image"]

TAG_LIMIT, GENRE_LIMIT, DETAILS_LIMIT = 20, 5, 1500

EN_GENRES = {"action", "adventure", "casual", "indie", "massively multiplayer", "racing", "rpg", "simulation",
             "sports", "strategy", "free to play", "early access"}



def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80]


def norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def read_rows(path: Path):
    with open(path, encoding="utf-8", newline="") as f:
        r = csv.reader(f)
        next(r)
        for row in r:
            if row:
                yield row


def clean_text(text: str, limit: int = 380) -> str:

    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        cut = text[:limit]
        text = (cut[: cut.rfind(" ")] if " " in cut else cut).rstrip(",;: ") + "…"
    return text


EN_WORDS = {"the", "and", "of", "you", "your", "with", "is", "are", "this", "that", "for", "from", "will", "can", "has", "have", "an", "it"}


def is_english(text: str) -> bool:


    words = re.findall(r"[a-z]+", text.lower())
    letters = [c for c in text if c.isalpha()]
    if len(words) < 12 or not letters or sum(c < "\u0080" for c in letters) / len(letters) < 0.9:
        return False
    return sum(w in EN_WORDS for w in words) / len(words) >= 0.12


def to_int(x: str, default: int = 0) -> int:
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return default


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="папка с распакованными CSV")
    ap.add_argument("--curated", default="data/games.csv", help="ручная база (добавляется первой)")
    ap.add_argument("--out", default="data/games_steam.csv")
    ap.add_argument("--limit", type=int, default=6000, help="сколько игр из Steam взять (по числу отзывов)")
    ap.add_argument("--min-reviews", type=int, default=300)
    ap.add_argument("--allow-adult", action="store_true", help="не отбрасывать игры с тегами 18+")
    args = ap.parse_args()
    src = Path(args.src)


    reviews: dict[int, tuple[int, int]] = {}
    for r in read_rows(src / "reviews.csv"):
        if len(r) < 5:
            continue
        pos, neg = to_int(r[3]), to_int(r[4])
        if pos + neg >= args.min_reviews:
            reviews[to_int(r[0])] = (pos, neg)
    print("игр с достаточным числом отзывов:", len(reviews))


    games: dict[int, dict] = {}
    for r in read_rows(src / "games.csv"):
        if len(r) < 5 or r[-1].strip() != "game":
            continue
        aid = to_int(r[0])
        if aid in reviews:
            games[aid] = {"title": r[1].strip(), "date": r[2], "free": r[3].strip() == "1"}
    print("из них type=game:", len(games))

    ids = set(games)
    tags: dict[int, list[str]] = {}
    for r in read_rows(src / "tags.csv"):
        if len(r) < 2:
            continue
        aid = to_int(r[0])
        if aid in ids:
            tags.setdefault(aid, []).append(r[1].strip())
    genres: dict[int, list[str]] = {}
    for r in read_rows(src / "genres.csv"):
        if len(r) < 2:
            continue
        aid = to_int(r[0])
        if aid in ids:
            if r[1].strip().lower() in EN_GENRES:
                genres.setdefault(aid, []).append(r[1].strip())
    coop: set[int] = set()
    for r in read_rows(src / "categories.csv"):
        if len(r) < 2:
            continue
        aid = to_int(r[0])
        if aid in ids and "co-op" in r[1].lower():
            coop.add(aid)
    spy: dict[int, tuple[float, float, float]] = {}
    for r in read_rows(src / "steamspy_insights.csv"):
        if len(r) < 10:
            continue
        aid = to_int(r[0])
        if aid in ids:

            spy[aid] = (to_int(r[5]) / 60, to_int(r[7]) / 60, to_int(r[9]) / 100)


    def adult(aid: int) -> bool:
        return bool({t.lower() for t in tags.get(aid, [])} & ADULT)

    order = sorted(ids, key=lambda a: sum(reviews[a]), reverse=True)
    if not args.allow_adult:
        order = [a for a in order if not adult(a)]


    curated: list[dict] = []
    if Path(args.curated).exists():
        with open(args.curated, encoding="utf-8", newline="") as f:
            curated = list(csv.DictReader(f))
    by_title = {}
    for a in sorted(ids, key=lambda x: sum(reviews[x]), reverse=True):
        key = norm(games[a]["title"])
        if key:
            by_title.setdefault(key, a)
    taken = set()
    for row in curated:

        cand_keys = [norm(re.sub(r"\([^)]*\)", " ", row["title"]))] + [norm(x) for x in (row.get("aliases") or "").split(";")]
        keys = [k for k in cand_keys if sum(c.isalpha() for c in k) >= 4]
        aid = to_int(row.get("steam_appid") or 0) or next((by_title[k] for k in keys if k in by_title), 0)
        if not aid and keys and len(keys[0].split()) >= 2:
            aid = next((a for k2, a in by_title.items() if k2.startswith(keys[0] + " ")), 0)
        row["steam_appid"] = aid
        keys_all = set(keys)
        taken |= keys_all
        if aid in reviews:
            pos, neg = reviews[aid]
            row["popularity"] = round(min(100.0, 100 * math.log10(pos + neg) / 6), 1)
        else:
            row["popularity"] = float(row.get("popularity") or row.get("rating") or 50)
        row.setdefault("image", "")


    chosen: list[int] = []
    seen_titles = set(taken)
    curated_appids = {int(r["steam_appid"]) for r in curated if r["steam_appid"]}
    for a in order:
        key = norm(games[a]["title"])
        if not key or key in seen_titles or a in curated_appids:
            continue
        seen_titles.add(key)
        chosen.append(a)
        if len(chosen) >= args.limit:
            break
    need = set(chosen) | {int(r["steam_appid"]) for r in curated if r["steam_appid"]}
    desc: dict[int, str] = {}
    long_desc: dict[int, str] = {}
    for r in read_rows(src / "descriptions.csv"):
        if len(r) < 2:
            continue
        aid = to_int(r[0])
        if aid in need:
            texts = [clean_text(r[i], DETAILS_LIMIT) for i in (1, 3, 2) if len(r) > i and r[i]]
            texts = [t for t in texts if is_english(t)]
            if texts:
                desc[aid] = clean_text(texts[0], 380)
                long_desc[aid] = max(texts, key=len)

    for row in curated:
        row["details"] = row.get("details") or long_desc.get(int(row["steam_appid"] or 0), "")
    rows = []
    used_ids = {row["id"] for row in curated}
    for a in chosen:
        g = games[a]
        pos, neg = reviews[a]
        total = pos + neg
        rating = round(100 * (pos + 8) / (total + 10), 1)
        tg = tags.get(a, [])[:TAG_LIMIT]
        low = {t.lower() for t in tg}
        difficulty = difficulty_from_tags(tg)
        avg_h, med_h, price = spy.get(a, (0, 0, 0))
        hours = round(avg_h or med_h, 1) or estimate_hours(tg, genres.get(a, []))
        tier = "free" if g["free"] or price <= 0 else "low" if price <= 15 else "mid" if price <= 35 else "high"
        year = re.search(r"(19|20)\d{2}", g["date"] or "")
        gid = slug(g["title"]) or f"app-{a}"
        if gid in used_ids:
            gid = f"{gid}-{a}"
        used_ids.add(gid)
        gl = genres.get(a, [])[:GENRE_LIMIT] or [t for t in tg if t.lower() in EN_GENRES][:GENRE_LIMIT]
        text = desc.get(a) or f"{g['title']}: {', '.join(gl + tg[:5])}."
        rows.append({
            "id": gid, "title": g["title"], "aliases": "", "year": year.group(0) if year else "",
            "genres": ";".join(gl), "tags": ";".join(t.replace(";", " ") for t in tg),
            "platforms": "PC", "difficulty": difficulty, "price_tier": tier, "hours": hours,
            "coop": int(a in coop or any("co-op" in t.lower() or t.lower() == "coop" for t in tg)), "rating": rating, "description": text,
            "details": long_desc.get(a, ""), "steam_appid": a,
            "popularity": round(min(100.0, 100 * math.log10(total) / 6), 1), "image": "",
        })

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUT_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(curated + rows)

    with open(args.curated, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUT_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(curated)
    print(f"Сохранено: {len(curated)} ручных + {len(rows)} из Steam → {args.out}")


if __name__ == "__main__":
    main()
