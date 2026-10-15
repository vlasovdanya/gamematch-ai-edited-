import json,sys,os
from pathlib import Path
from dataclasses import replace
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT))
os.environ['GAMEMATCH_OFFLINE']='1'
from gamematch.agent import GameMatchAgent
from gamematch.config import get_settings
from gamematch.llm import parse_json
from gamematch.planner import PLAN_SYSTEM
from gamematch.explain import SYSTEM
from defense import check
import csv

settings=replace(get_settings(),data_path=ROOT/'data/games_steam.csv',force_offline=True,clarify_mode='auto')
tests=list(csv.DictReader((HERE/'unseen.tsv').open(encoding='utf-8-sig'),delimiter='\t'))
source={g['id']:g for g in csv.DictReader((ROOT/'data/games_source.csv').open(encoding='utf-8'))}
log=HERE/'manual_messages.json'
trace=json.loads(log.read_text(encoding='utf-8')) if log.exists() else []
class Bridge:
    available=True
    count=0
    def json(self,system,user):
        obj=json.loads(user)
        if self.count==len(trace):
            msg=dict(system=system,user=obj)
            if '--replay' in sys.argv:
                sys.exit("Missing response")
            (HERE/'pending.json').write_text(json.dumps(msg,ensure_ascii=False),encoding='utf-8')
            if 'games' in obj:
                print(obj['query'])
                for g in obj['games']: print(g['id'],g['description'][:340],g['tags'][:6])
            else: print(obj,system.split('Допустимые теги: ')[-1][:550])
            sys.exit(0)
        step=trace[self.count]
        if step['system']!=system or step['user']!=obj:
            sys.exit('Replay stopped: current request differs from the original. Use --check-archive to validate saved explanations only.')
        self.count+=1
        return parse_json(json.dumps(step['response'],ensure_ascii=False))
bridge=Bridge()
agent=GameMatchAgent(llm=bridge,settings=settings)
if '--check-archive' in sys.argv:
    from gamematch.explain import guard
    accepted=total=0
    for step in trace:
        if 'games' not in step['user']:
            continue
        answers=step['response']['explanations']
        for item in step['user']['games']:
            game=agent.catalog.by_id[item['id']]
            if any(game.to_dict()[k]!=v for k,v in item.items()):
                sys.exit('Archived card differs: '+game.id)
            total+=1
            accepted+=int(guard(answers.get(game.id),game,step['user']['query'],agent.catalog.titles,set()))
    print(f'Archived explanations accepted: {accepted}/{total}')
    sys.exit(0 if accepted==total==15 else 1)
rows=[]
for n in [2,17,26]:
    case=tests[n-1]
    result=agent.chat(str(n),case['query'])
    games=[dict(title=g['title'],id=g['id'],why=g['why'],failed=[t for t in case['criteria'].split(';') if not check(source[g['id']],t)]) for g in result.results]
    print(n,result.explain_source,len(games),sum(not g['failed'] for g in games))
    rows.append(dict(case=n,**case,trace=result.trace,profile=result.profile,source=result.explain_source,games=games,reply=result.reply))
assert len(trace)==bridge.count
if '--replay' in sys.argv:
    assert rows==json.loads((HERE/'manual_results.json').read_text(encoding='utf-8'))['rows']
    print("Replay verified")
else:
    (HERE/'manual_results.json').write_text(json.dumps(dict(mode="ChatGPT manual relay, no API, no RAGAS",rows=rows),ensure_ascii=False,indent=2),encoding='utf-8')
