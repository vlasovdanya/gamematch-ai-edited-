import argparse
import csv
import json
import os
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/games_steam.csv"
CASES = ROOT / "evaluation/holdout.json"


def relevant(row, case):
    labels = set((row["tags"]+";"+row["genres"]).lower().split(";"))
    return (case["platform"] in row["platforms"].split(";")
            and all(labels.intersection(group) for group in case["required"])
            and (not case.get("coop") or row["coop"] == "1")
            and (not case.get("free") or row["price_tier"] == "free")
            and float(row["hours"]) <= case.get("limit", 1e6)
            and not any(word in t for word in case.get("exclude", []) for t in labels))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", type=Path, default=ROOT)
    parser.add_argument("--out", type=Path, default=ROOT/"evaluation/strict_after.json")
    args = parser.parse_args()
    sys.path.insert(0, str(args.engine.resolve()))
    os.environ.update(GAMEMATCH_DATA=str(DATA), GAMEMATCH_OFFLINE="1", GAMEMATCH_CLARIFY="auto")
    from gamematch.agent import GameMatchAgent
    a = GameMatchAgent()

    with (ROOT / "data/games_source.csv").open(encoding="utf-8") as f:
        db = {r["id"]:r for r in csv.DictReader(f)}
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    assert len({tuple(c["messages"]) for c in cases}) == len(cases)
    rows = []
    for case in cases:
        for msg in case["messages"]:
            r = a.chat(case["id"],msg)
        valid = {gid for gid,row in db.items() if relevant(row,case)}
        ids = [g["id"] for g in r.results[:5]]
        rows.append(dict(id=case["id"],group=case["group"],query=case["messages"],
                         available=len(valid),ids=ids, hits=[i in valid for i in ids],
                         precision=len(valid.intersection(ids))/5))
    def summary(rs):
        return dict(n=len(rs),precision=round(mean(r["precision"] for r in rs),4),
                    ceiling=round(mean(min(5,r["available"])/5 for r in rs),4))
    report = dict(total=summary(rows),groups={g:summary([r for r in rows if r["group"]==g])
                  for g in sorted({r["group"] for r in rows})})
    print(report)
    args.out.write_text(json.dumps({**report,"rows":rows},ensure_ascii=False,indent=2),encoding="utf-8")


if __name__ == "__main__":
    main()

