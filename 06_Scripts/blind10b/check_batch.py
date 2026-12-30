"""Read-only comparison of the fixed design and the files generated for it."""
import json,csv,subprocess,hashlib,sys,os
from pathlib import Path
os.chdir(Path(__file__).resolve().parents[2])
q=Path('07_QA/Blind10B')
root=Path('08_Exports/Blind10B')
gt=root.with_name('Blind10B_GT')
prior=root.with_name('Blind10_GT')
def read(p):return json.loads(p.read_text())
def trajectory(z):return hashlib.sha256(json.dumps([r['stand_pose'] for r in z['frames']]).encode()).hexdigest()
def pose(z):return tuple(x for row in z['lidar_to_stand'] for x in row)
covers={read(p)['stand'] for p in root.with_name('Fleet30').glob('??/gt.json')}
previous=[read(p) for p in prior.glob('??/gt.json')]
assert len(previous)==10
known={z['stand'] for z in previous}
jobs=read(q/'locked.json')
mapping=read(root/'stands.json')
assert len(covers)==16 and covers-known <= set(mapping.values()) <= covers and 'G513' in mapping.values()
assert mapping=={k:v['stand'] for k,v in jobs.items()}
assert len(set(mapping.values()))==len(set(r['model'] for r in jobs.values()))==len(mapping)==10
assert all(int(k)+261223800==r['seed'] for k,r in jobs.items())
seen={trajectory(z) for z in previous}
mounts={pose(z) for z in previous}
print('new gates',sorted(covers-known))
if 'prep' in sys.argv:
 files=[q/i/'params.json' for i in jobs]
else: files=[gt/i/'gt.json' for i in jobs]
for i,p in zip(jobs,files):
 z=read(p);tag=trajectory(z);mnt=pose(z)
 assert tag not in seen and mnt not in mounts
 assert z['seed']==jobs[i]['seed'] and z['model']==jobs[i]['model'] and z['stand']==mapping[i]
 assert z['frames'][-1]['stand_pose']==[0,0,0]
 assert len(z['frames'])==900 and z['lidar_to_stand'][2][3]==6 and abs(z['lidar_to_stand'][1][3])<=4
 seen.add(tag);mounts.add(mnt)
 print(i,z['model'],z['stand'],z['seed'],round(z['lidar_to_stand'][1][3],4),tag[:12])
if 'prep' in sys.argv:sys.exit()
assert not any(p.suffix=='.pcap' for d in [q,gt,root] for p in d.rglob('*'))
previous_ids={read(p)['data']['message_id'] for p in q.with_name('Blind10').glob('??/*.receipt.json')}
previous_chat={read(p)['data']['chat_id'] for p in q.with_name('Blind10').glob('??/*.receipt.json')}
assert len(previous_ids)==20 and len(previous_chat)==1
ids=set()
for i in jobs:
 z=read(gt/i/'verified.json')
 rows=list(csv.DictReader((q/i/'rays.csv').open()))
 assert len(rows)==z['rays']==z['matched'] and set(int(r['frame']) for r in rows)=={0,150,450,899}
 assert 'intersections Counter()' in (q/i/'clear.log').read_text()
 for kind in ['rgb','lidar']:
  r=read(q/i/(kind+'.receipt.json'));d=r['data']
  assert r['ok'] and d['chat_id'] in previous_chat and d['message_id'] not in previous_ids
  ids.add(d['message_id'])
assert len(ids)==20
print('verified',len(ids),'unique new receipts in original conversation')
