"""Reconcile the batch manifest, truth, decoded observations, file locations and text receipts."""
import batch as b
import json
from collections import Counter
from pathlib import Path
from nas import share, get, Q, R, B
import sys
n=int(sys.argv[1])
with share() as s:
 def load(k):return json.loads(get(s,k))
 plan=load(Q/'locked.json')
 ids=list(plan)[:n]
 p=load(Q/'progress.json')
 cases=load(R/'cases.json')
 assert p['ids']==ids and p['verified']==n and p['notified']==list(range(10,n+1,10))
 assert [v['id'] for v in cases]==ids
 assert load(R/'stands.json')=={i:plan[i]['stand'] for i in ids}
 hashes={Path(k):h for h,k in (l.split('  ',1) for l in get(s,R/'files.sha256').decode().splitlines())}
 expected=Counter({'.pcap':n,'.mp4':n*2,'gt.json':n,'lines.csv':n,'rays.csv':n})
 counts=Counter()
 sizes=Counter()
 for path,h in hashes.items():
  if path.suffix in ('.pcap','.mp4') or path.name in ('gt.json','lines.csv','rays.csv'):
   k=path.suffix if path.suffix in ('.pcap','.mp4') else path.name
   counts[k]+=1
  sizes[path.parts[0]]+=s.stat(path)[7]
 assert expected==counts
 rays=valid=alpha=0
 for i in ids:
  meta=load(Path('GT')/B/i/'gt.json')
  v=load(R/i/'verified.json')
  q=load(R/i/'QA/checks.json')
  assert v['id']==i and meta['seed']==plan[i]['seed'] and meta['model']==v['model']==plan[i]['model'] and meta['stand']==v['stand']==plan[i]['stand']
  assert v['frames']==len(meta['frames'])==900 and len(meta['stop_lines'])==6 and sum(l['target'] for l in meta['stop_lines'])==1
  assert v['rays']==v['matched']==q['first_pass']+q['alpha_review']
  assert q['packets']==810000 and q['beams']==207360000 and q['returns']==v['points']
  assert s.stat(R/i/'OT128.pcap')[7]==712800024
  content=load(Q/f'case-{i}.json')
  assert all(hashes[Path(path)]==h for path,h in content.items())
  rays+=v['rays'];valid+=v['points'];alpha+=v['rechecked']
 receipts=[load(Q/f'feishu-{i}.json') for i in range(10,n+1,10)]
 assert len(set(z['message_id'] for z in receipts))==n//10
 result=dict(name=B,checked=b.stamp(),groups=n,roles=dict(Counter(plan[i]["role"] for i in ids)),verification_files=len(hashes),models=dict(Counter(plan[i]['model'] for i in ids)),stands=len(set(plan[i]['stand'] for i in ids)),seeds=[plan[ids[0]]['seed'],plan[ids[-1]]['seed']],files=dict(counts),bytes=dict(sizes),bytes_total=sum(sizes.values()),frames_per_video=900,seconds_per_video=90,pcap_bytes_each=712800024,point_returns=valid,accepted_rays=rays,reviewed_rays=alpha,feishu_notifications=len(receipts),limits='OT128 simulation with generic calibration and approximate radiometry and noise. No claim of equivalence to physical hardware.')
 print(json.dumps(result,indent=2))
if n==200:
 assert Counter(z['role'] for z in plan.values())=={'passenger':60,'cargo':140}
 b.write(b.Q/'summary.json',result)
