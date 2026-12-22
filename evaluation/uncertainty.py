import json
from pathlib import Path
import numpy as np

here=Path(__file__).resolve().parent
a,b=[json.loads((here/f'unseen_{tag}.json').read_text(encoding="utf-8"))['rows'] for tag in ('v3','v4')]
assert [r['query'] for r in a]==[r['query'] for r in b]
scores=np.array([[r['hits'] for r in rows] for rows in (a,b)])/5
idx=np.random.default_rng(20261222).integers(0,len(a),size=(20000,len(a)))
before,after=scores[:,idx].mean(axis=-1)
def ci(arr):
    return np.round(np.percentile(arr,[2.5,97.5])*100,2).tolist()
print("Precision@5 (%)",ci(after))
print("Change (percentage points)",ci(after-before))
print("Improved / unchanged / worse",*(int(np.sum(f(scores[1],scores[0]))) for f in (np.greater,np.equal,np.less)))
