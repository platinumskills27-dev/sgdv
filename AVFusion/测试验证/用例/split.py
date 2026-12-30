"""Separate whole Blender objects by model, never randomize individual frames."""
from catalog import OUT, sha, Counter, json
from collections import defaultdict

def assign(rows):
    keys={}
    assets=defaultdict(Counter)
    seen=defaultdict(set)
    for r in rows:
        k=r['key']
        if k in keys or r['errors']: raise ValueError(k)
        for field in ('pcap','rgb','gt','trajectory','seed'):
            if field not in r: continue
            if r[field] in seen[field]: raise ValueError(('duplicate',k,field))
            seen[field].add(r[field])
        if k.startswith('ZHEC/'):
            keys[k]='demo' if k=='ZHEC/ZHEC346_20261224/250' else 'acceptance_candidate'
        elif k.startswith('ZBAA/Blind'): keys[k]='blind'
        elif k.startswith('ZBAA/') and r.get('asset'):
            assets[r['model']][r['asset']]+=1
            keys[k]=None
        else: raise ValueError(k)
    assignments={}
    for model,counts in sorted(assets.items()):
        if len(counts)!=3: raise ValueError(('review asset groups',model))
        for asset,role in zip(sorted(counts,key=lambda a:(-counts[a],a)),('train','validation','test')):
            if asset in assignments: raise ValueError(asset)
            assignments[asset]=role
    for r in rows:
        if keys[r['key']] is None: keys[r['key']]=assignments[r['asset']]
    return keys

if __name__=='__main__':
    rows=[json.loads(s) for a in ('ZBAA','ZHEC') for s in (OUT/f'{a}.jsonl').read_text().splitlines()]
    keys=assign(rows)
    for r in rows:
        if keys[r['key']] in ('train','validation') and (r['key'].startswith('ZHEC/') or '/Blind' in r['key']): raise ValueError(r['key'])
    manifest=json.dumps(keys,indent=2,sort_keys=True)+'\n'
    tag=sha(manifest.encode())[:12]
    (OUT/f'split-{tag}.json').write_text(manifest)
    print(tag,Counter(keys.values()))
    for model in sorted(set(r['model'] for r in rows if r['key'].startswith('ZBAA/Fleet'))):
        print(model,next(r['key'] for r in rows if keys[r['key']]=='train' and r['model']==model and '/Fleet200_' in r['key']))
