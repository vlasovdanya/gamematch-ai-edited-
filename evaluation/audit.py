from pathlib import Path
import json
import sys
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from gamematch.facets import features
from gamematch.data import load_games


def read(name):
    return json.loads((ROOT/"evaluation"/name).read_text(encoding="utf-8"))


def audit(report,db,raw):
    cases = read("testset_100.json")
    rows = read(report)["cases"]
    assert len(cases)==len(rows)
    unique, translated, complete, examples = {}, [], [], []
    original_labels = []
    for case, row in zip(cases,rows):
        assert case["id"] == row["id"]
        unique[tuple(case["messages"])] = row["precision"]
        if case["scenario"] == "как X, но Y":
            examples.append(row["precision"])
        tags = set(case["relevant_tags"])
        records = [db[title] for title in row["titles"]]
        original_labels.append(sum(bool(tags & raw[t]) for t in row["titles"])/5)
        translated.append(sum(bool(tags & record) for record in records)/5)
        if "тегами:" in case["messages"][0]:
            complete.append(sum(tags <= record for record in records)/5)
    return {key:round(mean(values),4) for key,values in {
        "unchanged_labels":original_labels,"original":[r["precision"] for r in rows], "original_unique":list(unique.values()),
        "bilingual_any":translated, "bilingual_all_explicit":complete, "original_references":examples}.items()}


if __name__ == "__main__":
    db = {g.title:features(g) for g in load_games(ROOT/"data/games_source.csv")}
    reports = ["baseline_repeat.json","report_iteration2.json","v2_localized.json","v3_raw.json","v3_localized.json"]
    raw = {g.title:{t.lower() for t in g.tags+g.genres} for g in load_games(ROOT/"data/games_source.csv")}
    results = {r:audit(r,db,raw) for r in reports}
    print(results)
    (ROOT/"evaluation/audit_summary.json").write_text(json.dumps(results,indent=2),encoding="utf-8")


    games = load_games(ROOT/"data/games_source.csv")
    lists = [set(q["relevant_tags"]) for q in read("testset_100.json")
             if "тегами:" in q["messages"][0]]
    both = sum(min(5,sum("PC" in g.platforms and tags <= db[g.title] and
                         bool(tags & raw[g.title]) for g in games)) for tags in lists)
    complete = round(results["report_iteration2.json"]["bilingual_all_explicit"]*5*len(lists))
    places = 5 * len(read("testset_100.json"))
    print("Both criteria:",both,"upper bound:",(places-complete+both)/places)
