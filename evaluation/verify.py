from pathlib import Path
import csv
import json
import os
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
os.chdir(ROOT)
os.environ.update(OPENBLAS_NUM_THREADS="1",GAMEMATCH_OFFLINE="1",GAMEMATCH_DATA=str(ROOT/"data/games_steam.csv"))
folder=ROOT/"results"/("offline-"+str(time.time_ns()))
folder.mkdir(parents=True)
print("Отчёты",folder)

def run(*args):
    subprocess.run([sys.executable,*map(str,args)],check=True)

run("-m","unittest","discover")
seen=set()
summary=[]
items=[]
bundle={}
for key,count in (("unseen",60),("defense",40)):
    path=folder/(key+".json")
    run("evaluation/defense.py","--cases","evaluation/"+key+".tsv","--out",path)
    data=json.loads(path.read_text(encoding="utf-8"))
    baseline=json.loads((ROOT/"evaluation"/(key+"_v4.json")).read_text(encoding="utf-8"))
    assert baseline["hashes"]==data["hashes"],"Изменились каталог или выборка"
    assert [(r["query"],r["criteria"]) for r in data["rows"]]==[(r["query"],r["criteria"]) for r in baseline["rows"]]
    bundle["test" if key=="unseen" else "dev"]=dict(before=baseline,after=data)
    rows=data["rows"]
    assert len(rows)==count
    for row in rows:
        q=" ".join(row["query"].casefold().split())
        assert q not in seen
        seen.add(q)
        assert row["hits"]==sum(not g["failed"] for g in row["games"])
        for game in row["games"]:
            items.append([key,row["query"],game["id"],game["title"],""])
    t=data["total"]
    assert t["hits"]==sum(row["hits"] for row in rows)
    summary.append(f"{key} · {count} сценариев · {t['hits']}/{5*count} · Precision@5 {t['p5']:.2%} · Hit@5 {t['hit5']:.2%} · P95 {t['p95_ms']} мс")
    if key=="unseen":
        passed=t["p5"]>=.85
with (folder/"expert.csv").open("w",encoding="utf-8-sig",newline="") as stream:
    writer=csv.writer(stream,delimiter=";")
    writer.writerow(["set","query","id","title","relevant"])
    writer.writerows(items)
summary.append("Порог 85% на повторном наборе "+("достигнут" if passed else "не достигнут"))
(folder/"summary.txt").write_text("\n".join(summary),encoding="utf-8-sig")
payload=json.dumps(bundle,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
html=(ROOT/"evaluation/v6.html").read_text(encoding="utf-8").replace('id="payload">{}</script>','id="payload">'+payload+'</script>')
(folder/"metrics.html").write_text(html,encoding="utf-8")
print(*summary,sep="\n")
if not passed:
    sys.exit(1)
