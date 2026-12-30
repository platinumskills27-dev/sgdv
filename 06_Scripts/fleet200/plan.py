from nas import *
from collections import Counter
guardmq()
s=Share()
prior=Path('Reg/Fleet100_20261223')
prev=prior/'QA'
def read(k):return json.loads(get(s,k))
assert read(prev/'progress.json')['state']=='finished'
assert read(prev/'summary.json')['roles']==dict(passenger=30,cargo=70)
assert 'verified 100 cases' in get(s,prev/'verify.log').decode()
assert s.sha(prev/'locked.json')==get(s,prev/'lock.sha256').decode().split()[0]
assert s.sha('Reg/StandLibrary/stand_library.json')==get(s,prev/'stand-input.sha256').decode().split()[0]
old=read(prev/'locked.json')
assert list(old)==[f'{n:02}' for n in range(1,101)]
groups={}
rows=list(old.values())
for n,row in enumerate(rows[:30]*2+rows[30:]*2,101):
 groups[str(n)]={**row,'seed':261224000+n}
assert len(groups)==200 and len({r['seed'] for r in groups.values()})==200
assert Counter(r['model'] for r in groups.values())==Counter(r['model'] for r in rows*2)
md=get(s,'index.md').decode()
prior_seeds={x.get('seed') for name in re.findall(r'\]\(Reg/([A-Za-z0-9_-]+)/files.sha256\)',md) for x in read('Reg/'+name+'/cases.json')}
assert prior_seeds.isdisjoint({z['seed'] for z in groups.values()})
print(Counter(z['model'] for z in groups.values()),len(prior_seeds))
for k in ['Reg','GT','Cal']:assert s.stat(Path(k)/B) is None
for k in ['Reg','GT','Cal']:s.mkdirs(Path(k)/B)
send(s,Q/'locked.json',groups,False)
send(s,Q/'lock.sha256',s.sha(Q/'locked.json')+'  locked.json\n',False)
for f in ('scene.sha256','stand-input.sha256'):send(s,Q/f,get(s,prev/f),False)
send(s,R/'报告.md',Path(__file__).with_name('notes.md').read_bytes(),False)
print(get(s,Q/'lock.sha256').decode())
s.close()
