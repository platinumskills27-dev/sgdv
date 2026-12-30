from pathlib import Path
import os,json,hashlib,datetime
D=Path(os.environ['D']);b=os.environ['B'];j=Path(os.environ['J']);q=D/'ZHEC';qa=q/'Reg'/b/'QA'
read=lambda p:json.loads(p.read_bytes())
assert not (D/'TEST数据').exists()
p=read(qa/'locked.json');progress=read(qa/'progress.json')
ids=sorted(x.stem[5:] for x in qa.glob('case-????.json'))
assert len(ids)==progress['accepted']
m=read(q/'GT'/b/'mounts.json')
old={line.split()[0] for line in (q/'Reg/ZHEC_TEST10_20261228/files.sha256').read_text().splitlines() if line.endswith('/OT128.pcap')}
assert len(old)==10
pool=[i for i in ids if int(i)>10]
L=[('A319',-2.9),('B737-800',-2.35),('A320neo',-1.28),('A320-200',2.32),('B757-200F',-.16),('A330-300','313'),('A340-300','314'),('B747-400','333'),('B777-300ER','348'),('A340-600','333')]
used=set();routes=set();samples=[]
for model,t in L:
 choices=[i for i in pool if p[i]['model']==model and (p[i]['stand'],p[i]['route']) not in routes and (p[i]['stand']==t if type(t)==str else p[i]['stand'] not in used)]
 def score(i):
  off=m[p[i]['stand']]['mast_lateral_m']
  return (0 if type(t)==str else abs(off-t),hashlib.sha256(('VDGS-test-20261230/'+i).encode()).hexdigest())
 i=min(choices,key=score);a=read(qa/f'case-{i}.json');h=read(qa/f'ingest-{i}.json')
 assert a['id']==i and a['model']==model and a['seed']==p[i]['seed'] and a['frames']==900
 assert a['stand']==p[i]['stand'] and a['route']==p[i]['route']
 v=read(q/'Reg'/b/i/'verified.json')
 assert v['matched']==v['rays']==a['rays']>=384
 pc=h[f'Reg/{b}/{i}/OT128.pcap'];assert pc not in old;old.add(pc)
 a['pcap_sha256']=pc;used.add(a['stand']);routes.add((a['stand'],a['route']))
 print(i,model,a['stand'],a['route'],a['role'],round(a['mast_lateral_m'],2),len(h))
 samples.append(a)
assert len(used)==9 and len(routes)==10
samples.sort(key=lambda x:x['id'])
d=dict(batch=b,selected_at=datetime.datetime.now().astimezone().isoformat(timespec='seconds'),samples=samples)
with (j/'selected.json').open('x') as f:json.dump(d,f,indent=2)
for f in ('index.md','index.html'):(j/(f+'.before')).write_bytes((D/f).read_bytes())
