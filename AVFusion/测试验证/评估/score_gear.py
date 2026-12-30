import json,sys,numpy as np
from pathlib import Path
from collections import Counter

def metrics(errors,total):
    a=np.abs(np.array(errors))
    return dict(candidates=len(errors),coverage=len(errors)/total,
                both_pass=int(np.sum((a<=.05).all(axis=1))) if len(a) else 0,
                cm=np.round(np.percentile(a,[50,95,99,100],axis=0)*100,3).tolist() if len(a) else [])
def score(data):
    err={k:[] for k in ('box','axis','joint')}
    reasons=Counter();total=0;rows=[]
    for case,preds in data.items():
        truth=json.loads((Path('/dev/shm/avfusion-labels/validation')/case/'val-reference.json').read_text())
        if set(preds)!=set(truth):raise ValueError(case)
        for i,p in preds.items():
            r=truth[i]
            if not r['valid']:continue
            total+=1;reasons[p['reason']]+=1
            row=dict(case=case,scan=int(i),score=p['score'],reason=p['reason'])
            for method in err:
                if p[method] is not None:
                    xy=np.array(r['R'])@p[method][:2]+r['center']
                    delta=xy-r['xy']
                    err[method].append(delta)
                    row[method]=delta.tolist()
            rows.append(row)
    return dict(evaluable=total,reasons=dict(reasons),percentiles=[50,95,99,100],
                results={k:metrics(e,total) for k,e in err.items()}),rows
if __name__=='__main__':
    base=Path(sys.argv[1])
    report,rows=score(json.loads((base/'measure.json').read_text()))
    (base/'gear-metrics.json').write_text(json.dumps(report,indent=2))
    (base/'gear-errors.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in rows))
    print(report)
