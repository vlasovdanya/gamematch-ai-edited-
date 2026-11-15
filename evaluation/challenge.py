import csv
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
os.chdir(ROOT)
os.environ["OPENBLAS_NUM_THREADS"]="1"
folder=ROOT/"results"
folder.mkdir(exist_ok=True)
seen=set()
for name in ("defense","unseen","challenge"):
    with open("evaluation/"+name+".tsv",encoding="utf-8-sig") as file:
        cases=list(csv.DictReader(file,delimiter="\t"))
        for case in cases:
            q=" ".join(case["query"].casefold().split())
            assert q and q not in seen
            seen.add(q)
assert len(cases)==105 and len(seen)==205
out=folder/"challenge.json"
subprocess.run([sys.executable,"evaluation/defense.py","--cases","evaluation/challenge.tsv","--out",str(out)],check=True)
report=json.loads(out.read_text(encoding="utf-8"))
assert len(report["rows"])==105
print("CHALLENGE_TOTAL",json.dumps(report["total"]))
for name,group in report["groups"].items():
    rows=[row for row in report["rows"] if row["group"]==name]
    assert len(rows)==15
    print("CHALLENGE_GROUP",name,group["hits"],sum(min(5,r["available"]) for r in rows),sum(r["hits"]>0 for r in rows))
print("CHALLENGE_ROWS",json.dumps([[r["hits"],r["available"]] for r in report["rows"]]))

saved=json.loads((ROOT/"evaluation/challenge_summary.json").read_text(encoding="utf-8"))["rows"]
fresh=[{key:r[key] for key in ("group","query","criteria","hits","available")} for r in report["rows"]]
if fresh!=saved:
    sys.exit("Результаты отличаются от опубликованной проверки. Сравните результаты перед обновлением отчёта.")
