"""Re-run the decision rules on saved per-scan features, independently of the labels."""
import json
from collections import Counter
from pathlib import Path
from 算法.src.识别.激光轮廓判断 import Decision


def replay(records):
    d=Decision()
    stats=Counter()
    for r in records:
        g=d.candidates(r['case'],r['index']*.1,r['raw'])
        output=d.resolve(g)
        if r['flag']=='warming':
            stats['warming']+=1
            continue
        names=g['candidates']
        stats['evaluated']+=1
        if not names:
            stats[g['reason']]+=1
        else:
            stats['with_candidates']+=1
            stats['retained']+=r['model'] in names
            stats['three']+=len(names)==3
            stats['reduced']+=len(names)<len(d.lib.records)
            stats['single']+=len(names)==1
        level=output['level']
        stats[level]+=1
        if level!='UNKNOWN':
            stats['wrong_output']+=output['label'] not in (r['model'],d.lib.family(r['model']))
    return dict(stats)

if __name__=='__main__':
    dst=Path('测试验证/结果/P11-001')
    summary=replay(map(json.loads,(dst/'validation.jsonl').read_text().splitlines()))
    print(summary)
    (dst/'summary.json').write_text(json.dumps(summary,indent=2))
