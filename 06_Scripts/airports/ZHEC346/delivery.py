from pathlib import Path
import json,hashlib,os,subprocess as sp,sys,csv,io,shutil,tarfile,re
from share import Share
V=Path.home()/'mingqi_workspace/VDGS';A=Path(__file__).resolve().parent
from network import M,Network,client
def digest(p):
 if isinstance(p,Network):return client().sha(p.rel())
 with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def get(p):return json.loads(p.read_bytes())

import datetime,time,uuid,fcntl,concurrent.futures as cf
B='ZHEC346_20261224'
D=Path('/run/media/westwell/3a49dbaf-18a9-4c55-a7f8-a8a3bd3aaaaa/VDGS/ZHEC')
ram='/dev/shm/'+B
sensor=get(A/'handoff.json')
public=json.dumps({k:sensor[k] for k in ['airport','stand','camera','rectified_camera','T_camera_from_lidar','translation_unit','lidar']},indent=2).encode()
def root(i):return D if int(i)<=50 else M
def guard(R):
 if R==D:assert sp.check_output(['findmnt','-n','-o','SOURCE','-T',str(D)],text=True).strip()=='/dev/sdb3'
 else:assert R==M and any(a.startswith('mq.internal:/volume1/MQ '+str(M.parents[1])+' nfs') for a in Path('/proc/mounts').read_text().splitlines())
 if R==M:assert R.is_dir() and R.space()>2000000000
 else:assert R.resolve()==R and R.is_dir() and shutil.disk_usage(R).free>2000000000
def now():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def write(p,data):
 if not isinstance(data,bytes):data=(data if isinstance(data,str) else json.dumps(data,ensure_ascii=False,indent=2)).encode()
 if M in p.parents:
  s=Share()
  try:s.put(p.relative_to(M),io.BytesIO(data),hashlib.sha256(data).hexdigest(),True)
  finally:s.close()
 else:
  assert D in p.parents and D.parents[1].is_mount()
  p.parent.mkdir(parents=True,exist_ok=True)
  tmp=p.with_name('.'+uuid.uuid4().hex+'.part')
  with tmp.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
  assert tmp.read_bytes()==data
  tmp.replace(p)
def put_file(R,p,src,h,s):
 if s:
  if s.stat(p):assert s.sha(p)==h
  else:
   with src.open('rb') as f:s.put(p,f,h)
  return
 dest=R/p
 if dest.exists():assert digest(dest)==h;return
 dest.parent.mkdir(parents=True,exist_ok=True)
 tmp=dest.with_name('.'+uuid.uuid4().hex+'.part')
 with tmp.open('xb') as f,src.open('rb') as inp:
  shutil.copyfileobj(inp,f,2**20);f.flush();os.fsync(f.fileno())
 assert digest(tmp)==h
 os.link(tmp,dest);tmp.unlink()
def receive(i):
 R=root(i);guard(R)
 temp=Path(ram)/'staging'/i;Q=R/'Reg'/B/'QA'
 assert digest(Q/'locked.json')==(Q/'lock.sha256').read_text().split()[0]
 spec=get(Q/'locked.json')[i]
 if (Q/f'case-{i}.json').is_file():return
 assert os.path.ismount('/dev/shm') and shutil.disk_usage('/dev/shm').free>1500000000
 for cat in ['Cal','Reg','GT']:(temp/cat).mkdir(exist_ok=True,parents=True)
 qa=temp/'Reg/QA';qa.mkdir(exist_ok=True)
 names=['gt.json','lines.csv','rgb.mp4','lidar.mp4','OT128.pcap','angles.csv','fire.csv','verified.json','rgb.png','lidar.png','SHA256SUMS']
 cmd=f'cd {ram} && test -f work/{i}/verified.json && tar cf - work/{i}/{{'+','.join(names)+'} '+f'{i}/*.log {i}/case {i}/scene.json {i}/secondary.json {i}/precision.json {i}/rays.csv'
 seen=set()
 with sp.Popen(['wellocean',cmd],stdout=sp.PIPE) as ps:
  with tarfile.open(fileobj=ps.stdout,mode='r|',bufsize=1024*1024) as tar:
   for item in tar:
    p=Path(item.name)
    assert item.isfile() and not p.is_absolute() and '..' not in p.parts and p.name not in seen
    seen.add(p.name)
    if p.parent==Path('work')/i:
     assert p.name in names
     folder='Cal' if p.suffix=='.mp4' else 'GT' if p.name in ('gt.json','lines.csv') else 'Reg'
     dest=temp/folder/p.name if p.name!='SHA256SUMS' else qa/'source.sha256'
    else:
     assert p.parent==Path(i) and (p.suffix=='.log' or p.name in ['rays.csv','case','secondary.json','precision.json','scene.json'])
     dest=qa/p.name
    with dest.open('wb') as out:shutil.copyfileobj(tar.extractfile(item),out,1024*1024)
    assert dest.stat().st_size==item.size
  ps.stdout.read()
  if ps.wait():raise IOError('tar stream error')
 assert set(names)<=seen
 truth=get(temp/'GT/gt.json');v=get(temp/'Reg/verified.json')
 assert v['id']==i and truth['seed']==spec['seed'] and truth['airport']=='ZHEC'
 assert all(truth[k]==v[k]==spec[k] for k in ('model','stand','source'))
 assert truth['lidar_to_stand']==sensor['T_stand_from_lidar'] and truth['camera_to_stand']==sensor['T_stand_from_camera']
 assert truth['camera']==sensor['camera'] and truth['lidar_to_camera']==sensor['T_camera_from_lidar']
 assert truth['sensor_sha256']==spec['sensor_sha256']==digest(A/'handoff.json')
 assert v['frames']==len(truth['frames'])==900 and len(truth['stop_lines'])==len(spec['layout']['stop_lines'])
 assert truth['frames'][-1]['stand_pose']==[1.304,0,0] and abs(v['mount_y_m'])<=4 and 0<v['drift_m']<=2
 assert (qa/'case').read_text().split()==[spec['stand'],'0']
 assert 'intersections Counter()' in (qa/'clear.log').read_text()
 assert (qa/'decode.log').read_text().splitlines()[-1]=='points '+str(v['points']) and v['points']>0
 assert (temp/'Reg/OT128.pcap').stat().st_size==712800024
 rays=list(csv.DictReader(open(qa/'rays.csv')))
 assert len(rays)==v['rays']==v['matched']>0 and {r['frame'] for r in rays}=={'0','150','450','899'}
 assert spec['role']==truth['role']
 if spec['role']=='cargo':
  mast=truth['mast']
  assert truth['support']=='mast' and mast['apron']==3 and mast['marking_face']==spec['face']
  assert mast['support_hit'][0]=='VDGS_Mast_arm' and len(mast['ground_hits'])==5
  assert all(o.startswith('Ramp') and abs(7-d)<.06 for o,d in mast['ground_hits'])
  assert all(any(pref in r['expected'] for r in rays) for pref in ('VDGS_Mast_',spec['source'],'mast.','Ramp'))
  assert truth['label_basis']==spec['layout']['stop_lines'][1]['aircraft'] and 'B757-200' in truth['label_basis']
 else:
  assert truth['role']=='passenger' and truth['support']=='terminal_wall'
  assert truth['wall_hit']==[truth['terminal'],0.5] and all(any(pref in r['expected'] for r in rays) for pref in ('Jetway','Stopboard',spec['source'],'mast.'))
 assert len(list(csv.reader(open(temp/'GT/lines.csv',encoding='utf-8-sig'))))==len(truth['stop_lines'])+2
 assert all(x['labels']==y['aircraft'] for x,y in zip(truth['stop_lines'],spec['layout']['stop_lines']))
 sp.run(['02_Tools/tour-env/bin/python',str(A/'audit_data.py'),str(temp)],check=True)
 sums={n:h for h,n in (x.split() for x in (qa/'source.sha256').read_text().splitlines())}
 assert set(sums)==set(names[:7])
 checks={}
 for n,h in sums.items():
  src,=temp.glob('*/'+n);assert digest(src)==h
  checks[str(Path(src.parent.name)/B/i/n)]=h
 (temp/'Reg/SHA256SUMS').write_text(''.join(f'{h}  {n}\n' for n,h in checks.items()))

 (temp/'Reg/camera.json').write_bytes(public)
 files={};s=Share() if R==M else None
 try:
  for src in sorted(temp.rglob('*'),key=lambda f:f.name=='verified.json'):
   if not src.is_file():continue
   cat,*rel=src.relative_to(temp).parts
   assert cat in ['Cal','GT','Reg']
   p=Path(cat)/B/i/Path(*rel);h=digest(src)
   put_file(R,p,src,h,s)
   files[str(p)]=h
 finally:
  if s:s.close()
 write(Q/('case-'+i+'.json'),files)
 shutil.rmtree(temp)
 print(now(),'accepted',i,len(files),flush=True)
