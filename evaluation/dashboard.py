from pathlib import Path
import json
from hashlib import sha256
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
bundle={}
queries=set()
for key,stem,size in [('test','unseen',60),('dev','defense',40)]:
    pair={}
    for name,version in [('before','v3'),('after','v4')]:
        report=json.loads((HERE/f'{stem}_{version}.json').read_text(encoding='utf-8'))
        assert len(report['rows'])==size
        for file in [HERE/(stem+'.tsv'),ROOT/'data/games_source.csv',ROOT/'data/games_steam.csv']:
            assert sha256(file.read_bytes()).hexdigest()==report['hashes'][file.name]
        assert report['total']['hits']==sum(r['hits'] for r in report['rows'])
        for r in report['rows']:
            assert sum(not g['failed'] for g in r['games'])==r['hits']<=min(5,r['available'])
        pair[name]=report
    for a,b in zip(pair['before']['rows'],pair['after']['rows'],strict=True):
        assert all(a[k]==b[k] for k in ('group','query','criteria','available'))
        assert a['query'] not in queries
        queries.add(a['query'])
    bundle[key]=pair
payload=json.dumps(bundle,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
page=(HERE/'dashboard.html').read_text(encoding='utf-8').replace('id="payload">{}</script>', 'id="payload">'+payload+'</script>')
(ROOT/'gamematch/web/metrics.html').write_text(page,encoding='utf-8')
print('Validated', len(queries), 'distinct scenarios')
