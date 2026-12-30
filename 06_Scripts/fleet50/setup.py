import os,json,hashlib,shutil
from pathlib import Path
B='Fleet50_20261223'
base=Path.home()/'MQ'/'VDGS'/'ZBAA'
assert base.parents[1].is_mount() and shutil.disk_usage(base).free>55*10**9
src=Path("06_Scripts/blind10b")
dst=Path("06_Scripts/fleet50")
q=base/'Reg'/B/'QA'
plans=[list(json.loads((base/'Reg'/name/'QA/locked.json').read_text()).values()) for name in ('Blind10B','Blind10')]
groups={}
for n in range(50):
 block,i=divmod(n,10)
 x=plans[block%2][i].copy()
 if block==4 and i in (1,3,5,6,8):x=plans[1][i].copy()
 x['seed']=261223900+n+1
 groups[f'{n+1:02}']=x
print(len(set(i['stand'] for i in groups.values())),len(set(i['model'] for i in groups.values())))
for name in ('Cal','Reg','GT'):
 assert not (base/name/B).exists()
for name in ('Cal','Reg','GT'):(base/name/B).mkdir()
q.mkdir()
(q/'locked.json').write_text(json.dumps(groups,indent=2))
(q/'lock.sha256').write_text(hashlib.sha256((q/'locked.json').read_bytes()).hexdigest()+'  locked.json\n')
shutil.copyfile('07_QA/signs/output.sha256',q/'scene.sha256')
for name in 'base.py cases.py clearance.py export.py validate.py inspect_rays.py precision.py scan.py render.py run.sh go.sh video.sh start.sh pipeline.sh certify.py'.split():
 t=(src/name).read_text().replace('06_Scripts/blind10b','06_Scripts/fleet50').replace('07_QA/Blind10B','/dev/shm/'+B).replace('05_Models/PEK_Fleet','05_Models/Signs/PEK_Fleet')
 t=t.replace('qa=$PWD//dev','qa=/dev')
 if name=='render.py':t=t.replace("json.dump(meta,open(out/'gt.json','w'))","assert meta==json.load(open(out/'gt.json'))")
 if name=='start.sh':
  t=t.replace('for i in 0','pids=()\nfor i in 0').replace('& done\nwait','& pids+=($!); done\nfor pid in "${pids[@]}"; do wait "$pid"; done')
 if name=='pipeline.sh': t=t.split('for n in {1..10}')[0]+'run "$1" "$2"\n'
 if name=='certify.py':t=t.split('from publish import')[0]+'certify(os.environ["ID"])\n'
 if name=='export.py':t=t.replace('np.minimum(idx,5)]);uvs','np.minimum(idx,len(mapping)-1)]);uvs')
 (dst/name).write_text(t)
