import argparse
import csv
import json
import sys
from pathlib import Path
from statistics import mean

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gamematch.config import get_settings

def ratings(path):
    latest={}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            row=json.loads(line)
            if row.get("comment")=="csat-v6" and row.get("session_id") and row.get("rating") in range(1,6):
                latest[row["session_id"]]=row["rating"]
    return list(latest.values())

def experts(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        rows=[r for r in csv.DictReader(f,delimiter=";") if r["set"]=="unseen"]
    if not rows or len(set((r["query"],r["id"]) for r in rows))!=len(rows):
        raise ValueError("Нет ответов или есть дубликаты")
    marked=[int(r["relevant"]) for r in rows if r["relevant"] in ("0","1")]
    print(f"Экспертная разметка — {len(marked)}/{len(rows)}")
    if len(marked)==len(rows) and len({r["query"] for r in rows})==60:
        print(f"Доля одобренных рекомендаций — {mean(marked):.1%}")
    else:
        print("Оценка не завершена")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--expert",type=Path)
    args=parser.parse_args()
    scores=ratings(get_settings().cache_dir/"feedback.jsonl")
    if scores:
        print(f"Оценённых сессий — {len(scores)}. Среднее — {mean(scores):.2f}/5. Доля оценок 4–5 — {mean(x>=4 for x in scores):.1%}")
    else:
        print("Пока нет оценок по пятибалльной шкале v6")
    if args.expert:
        experts(args.expert)
