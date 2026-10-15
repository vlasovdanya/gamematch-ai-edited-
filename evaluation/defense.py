import argparse, csv, json, math, os, sys, time
from pathlib import Path
from statistics import mean
from hashlib import sha256
ROOT=Path(__file__).resolve().parents[1]
HERE=ROOT/'evaluation'
SOURCE=ROOT/'data/games_source.csv'
CASES=HERE/'defense.tsv'
CATALOG=ROOT/'data/games_steam.csv'


def check(g, rule):
    if rule in ('PC','PlayStation','Xbox','Switch','Mobile'):
        return rule in g['platforms'].split(';')
    if rule.startswith('~'):
        return g['title'].casefold()!=rule[1:].casefold()
    if rule=='coop': return g['coop']=='1'
    if rule=='free': return g['price_tier']=='free'
    if rule=='easy': return g['difficulty']=='easy'
    if rule.startswith('h') and rule[1:].isdigit():
        return float(g['hours'])<=int(rule[1:])
    feats=set((g['tags']+';'+g['genres']).lower().split(';'))
    if rule.startswith('!'):
        return not any(x in t for x in rule[1:].split('|') for t in feats)
    return bool(feats.intersection(rule.split('|')))


def summary(rows):
    return dict(n=len(rows),hits=sum(r['hits'] for r in rows),
                p5=mean(r['hits']/5 for r in rows),hit5=mean(r['hits']>0 for r in rows),
                ceiling=mean(min(r['available'],5)/5 for r in rows),
                p95_ms=sorted(r['ms'] for r in rows)[math.ceil(.95*len(rows))-1])


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--engine',type=Path,default=ROOT)
    parser.add_argument('--out',type=Path,default=HERE/'defense_v4.json')
    parser.add_argument('--cases',type=Path,default=CASES)
    args=parser.parse_args()
    os.environ.update(GAMEMATCH_OFFLINE='1',GAMEMATCH_DATA=str(CATALOG),GAMEMATCH_CLARIFY='auto')
    sys.path.insert(0,str(args.engine.resolve()))
    from gamematch.agent import GameMatchAgent
    with SOURCE.open(encoding='utf-8-sig') as f: db={g['id']:g for g in csv.DictReader(f)}
    with args.cases.open(encoding='utf-8-sig') as f: cases=list(csv.DictReader(f,delimiter='\t'))
    assert len(set(q['query'] for q in cases))==len(cases)
    agent=GameMatchAgent()
    assert not agent.llm.available
    rows=[]
    for i,case in enumerate(cases):
        rules=case['criteria'].split(';')
        valid={gid for gid,g in db.items() if all(check(g,x) for x in rules)}
        for msg in case['query'].split(' // '):
            start=time.perf_counter()
            reply=agent.chat(str(i),msg)
            ms=round(1000*(time.perf_counter()-start),1)
        games=[]; seen=set()
        for g in reply.results[:5]:
            gid=g['id']
            failed=[x for x in rules if not check(db[gid],x)]
            if gid in seen: failed.append('duplicate')
            seen.add(gid)
            games.append(dict(id=gid,title=g['title'],failed=failed))
        rows.append(dict(**case,games=games,ms=ms,available=len(valid),
                         hits=sum(not g['failed'] for g in games)))
    groups={k:summary([r for r in rows if r['group']==k]) for k in dict.fromkeys(r['group'] for r in rows)}
    hashes={p.name:sha256(p.read_bytes()).hexdigest() for p in (SOURCE,args.cases,CATALOG)}
    report=dict(total=summary(rows),groups=groups,hashes=hashes,engine=agent.engine,index=agent.catalog.index.backend,
                embedder=agent.catalog.embedder.name,rows=rows)
    args.out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(report['total'],groups)


if __name__=='__main__': main()
