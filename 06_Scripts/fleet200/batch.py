"""Fleet200 runner. All published data received via SSH from remote tmpfs into MQ."""
import json, csv, hashlib, os, re, sys, time, subprocess as sp, shutil, tarfile, fcntl
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import traceback
HERE=Path(__file__).resolve().parent
os.chdir(HERE.parents[1])
sys.path.insert(0,str(HERE.parent/'store'))
from layout import digest, csvdata
from pcap import BASE,guard
from nas import guardmq,upload,RAMROOT,share,get,send,update_index
from publish import put
from verify import verify_index, manifest
B='Fleet200_20261223'
R=BASE/'Reg'/B
Q=R/'QA'
RAM='/dev/shm/'+B
SSH=['wellocean']
def check():
 guardmq()
 assert shutil.disk_usage(RAMROOT).free>1200000000
def mqget(p):
 with share() as store:return get(store,p.relative_to(BASE))
def present(p):
 with share() as store:return store.stat(p.relative_to(BASE)) is not None
def stamp():return datetime.now().astimezone().isoformat(timespec='seconds')
def write(p,d):
 check()
 if not isinstance(d,bytes):d=(d if isinstance(d,str) else json.dumps(d,ensure_ascii=False,indent=2)).encode()
 with share() as store:send(store,p.relative_to(BASE),d)
def read(p):
 if BASE in p.parents:
  with share() as store:return json.loads(get(store,p.relative_to(BASE)))
 return json.loads(p.read_text())
import threading
loglock=threading.Lock()
def log(*s):
 with loglock,share() as store:
  line=stamp()+' '+' '.join(map(str,s))+'\n'
  k=(Q/'batch.log').relative_to(BASE)
  old=get(store,k) if store.stat(k) else b''
  send(store,k,old+line.encode())
  print(line,flush=True,end='')

def remote(command,**kw):return sp.run(SSH+[command],check=True,**kw)
def prepare():
 check()
 assert digest(mqget(Q/'locked.json'))==mqget(Q/'lock.sha256').decode().split()[0]
 remote('cd ~/mingqi_workspace/VDGS && sha256sum -c -',input=mqget(Q/'scene.sha256'))
 remote(f'set -eu; test "$(findmnt -no FSTYPE -T /dev/shm)" = tmpfs; mkdir -p -m700 {RAM}; cd {RAM}; cat >locked.tmp; sha256sum locked.tmp | grep -q ^{digest(mqget(Q/"locked.json"))}; mv locked.tmp locked.json; sha256sum locked.json >lock.sha256',input=mqget(Q/'locked.json'))
 assert [v['seed'] for v in plan.values()]==list(range(261224101,261224301))
 assert list(plan)==[f'{i:02}' for i in range(101,301)] and len(set(v['seed'] for v in plan.values()))==200
def work(i):
 check()
 log('render',i)
 cmd=f'cd ~/mingqi_workspace/VDGS && bash 06_Scripts/fleet200/worker.sh {i}'
 res=sp.run(SSH+[cmd],stdout=sp.PIPE,stderr=sp.STDOUT,timeout=2400)
 write(Q/f'worker-{i}.log',res.stdout)
 res.check_returncode()
def receive(i):
 check()
 guardmq()
 temp=RAMROOT/'work'/i
 for k in ['Cal','Reg','GT']:(temp/k).mkdir(exist_ok=True,parents=True)
 qa=temp/'Reg'/'QA';qa.mkdir(exist_ok=True)
 names=['gt.json','lines.csv','rgb.mp4','lidar.mp4','OT128.pcap','angles.csv','fire.csv','verified.json','rgb.png','lidar.png','SHA256SUMS']
 cmd=f'cd {RAM} && test -f work/{i}/verified.json && tar cf - work/{i}/{{'+','.join(names)+'} '+f'{i}/*.log {i}/case {i}/scene.json {i}/secondary.json {i}/precision.json {i}/rays.csv'
 seen=set()
 with sp.Popen(SSH+[cmd],stdout=sp.PIPE) as ps:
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
    with dest.open('wb') as out:
     shutil.copyfileobj(tar.extractfile(item),out,1024*1024)
     out.flush();os.fsync(out.fileno())
    assert dest.stat().st_size==item.size
  ps.stdout.read()
  if ps.wait():raise IOError('tar stream error')
 assert set(names)<=seen
 truth=read(temp/'GT/gt.json');v=read(temp/'Reg/verified.json');spec=plan[i]
 assert v['id']==i and truth['seed']==spec['seed'] and truth['base_gate']=='G'+spec['source_gate']
 assert all(truth[k]==v[k]==spec[k] for k in ('model','stand'))
 assert v['frames']==len(truth['frames'])==900 and len(truth['stop_lines'])==6
 assert truth['frames'][-1]['stand_pose']==[0,0,0] and abs(v['mount_y_m'])<=4 and 0<v['drift_m']<=2
 assert (qa/'case').read_text().split()==[spec['stand'][1:],'0']
 assert 'intersections Counter()' in (qa/'clear.log').read_text()
 assert (qa/'decode.log').read_text().splitlines()[-1]=='points '+str(v['points']) and v['points']>0
 assert (temp/'Reg/OT128.pcap').stat().st_size==712800024
 with (qa/'rays.csv').open() as f:rays=list(csv.DictReader(f))
 assert len(rays)==v['rays']==v['matched']>0 and {r['frame'] for r in rays}=={'0','150','450','899'}
 assert spec['role']==truth['role']
 if spec['role']=='cargo':
  assert truth['support']=='mast' and any(r['expected'].startswith('VDGS_Mast_') for r in rays)
  assert v['bar']==spec['target_bar'] and len(truth['mast']['ground_hits'])==5
 else:assert truth['support']=='terminal_wall' and any('Jetway' in r['expected'] for r in rays)
 with (temp/'GT/lines.csv').open(encoding='utf-8-sig') as f:assert len(list(csv.reader(f)))==8
 sp.run(['02_Tools/tour-env/bin/python',str(HERE/'audit_data.py'),str(temp)],check=True)
 sums=manifest(qa/'source.sha256')
 assert set(sums)=={Path(n) for n in names[:7]}
 entries=[]
 for filename,h in sums.items():
  path,=temp.glob('*/'+str(filename))
  assert digest(path)==h
  entries.append(f'{h}  {path.parent.name}/{B}/{i}/{filename}\n')
 (temp/'Reg/SHA256SUMS').write_text(''.join(entries))
 upload(i,temp)
 shutil.rmtree(temp)
 return v
def cleanup(i):
 assert i in plan and i.isdecimal() and present(R/i/'verified.json')
 remote(f'cd {RAM} && test "$(findmnt -no FSTYPE -T .)" = tmpfs && flock -n {i}.lock rm -rf -- {i} work/{i}')
def publish(ids):
 check()
 cases=[];files={};rows=[];stands={}
 for i in ids:
  v=read(R/i/'verified.json')
  assert v['id']==i and v['model']==plan[i]['model'] and v['stand']==plan[i]['stand']
  stands[i]=v['stand']
  cases.append(dict(batch=B,id=i,role=plan[i]['role'],model=v['model'],stand=v['stand'],seed=plan[i]['seed'],linefile='lines.csv',rays=v['rays']))
  rows.append([i,plan[i]['role'],v['bar'],v['model'],v['stand'],plan[i]['seed'],v['mount_y_m'],v['drift_m'],v['points'],v['rays'],v['rechecked']])
  files.update({Path(k):h for h,k in (l.split('  ',1) for l in mqget(R/i/'SHA256SUMS').decode().splitlines())})
  for key,h in read(Q/f'case-{i}.json').items():
   k=Path(key)
   if k in files:assert files[k]==h
   files[k]=h
 write(R/'inventory.csv',csvdata([['id','role','target_bar','model','stand','seed','mount_y_m','drift_m','points','rays','rechecked']]+rows))
 write(R/'stands.json',stands)
 for f in [R/'inventory.csv',R/'stands.json',R/'报告.md',Q/'locked.json',Q/'lock.sha256',Q/'scene.sha256',Q/'stand-input.sha256']:
  files[f.relative_to(BASE)]=digest(mqget(f))
 b=json.dumps(cases,indent=2).encode()
 files[(R/'cases.json').relative_to(BASE)]=digest(b)
 write(R/'files.sha256',''.join(f'{h}  {p}\n' for p,h in sorted(files.items())))
 write(R/'cases.json',b)
 with share() as store:update_index(store)
 log('indexed',len(ids))
def notify(n):
 check()
 assert n in range(10,201,10) and len(read(R/'cases.json'))>=n
 dst=Q/f'feishu-{n}.json'
 with share() as store:sent=store.stat(dst.relative_to(BASE))
 if sent:
  assert read(dst)['message_id']
  return
 target=__import__('os').environ['VDGS_FEISHU_USER_ID']
 chat=read(BASE/'Reg/Blind10B/01/QA/rgb.receipt.json')['data']['chat_id']
 role='客机' if n<=60 else '货机'
 msg=f'VDGS 靠泊仿真 {B}\n已完成并验收 {n}/200 组。本次为 {n+91}–{n+100} 组{role}，每组包含 90 秒 RGB、纯点云回放、OT128 仿真 PCAP 和逐帧真值。\n共享盘 ~/MQ/VDGS/ZBAA/，在 Cal、Reg、GT 下查找 {B}。目录索引已更新。'
 if n==200:msg+='\n本批 60 组客机和 140 组货机已全部生成并通过文件与几何校验。'
 args=['lark-cli','im','+messages-send','--as','bot','--user-id',target,'--text',msg,'--idempotency-key',f'vdgs-{B}-{n}']
 for j in range(5):
  try:
   res=sp.run(args,capture_output=True,timeout=60,check=True)
   receipt=json.loads(res.stdout)
   assert receipt['ok'] and receipt['data']['message_id'] and receipt['data']['chat_id']==chat
   write(dst,{k:receipt['data'][k] for k in ('message_id','create_time')})
   log('Feishu receipt',n,receipt['data']['message_id'])
   return
  except (ValueError,KeyError,AssertionError,sp.SubprocessError) as ex:
   log('Feishu retry',n,j,type(ex).__name__)
   time.sleep(10*(j+1))
 raise RuntimeError(f'Feishu receipt missing at {n}')
def progress(ids,state):
 write(Q/'progress.json',dict(batch=B,verified=len(ids),ids=ids,total=200,state=state,updated=stamp(),
        notified=[n for n in range(10,201,10) if present(Q/f'feishu-{n}.json')]))
def done(ids):
 n=len(ids)
 log('accepted',n,ids[-1])
 progress(ids,'publishing')
 if n==1 or n%10==0:
  publish(ids)
 if n==200:
  records={k:h for h,k in (l.split('  ',1) for l in mqget(R/'files.sha256').decode().splitlines())}
  assert len([k for k in records if k.endswith('.pcap')])==200
  assert len([k for k in records if k.endswith('.mp4')])==400
  assert len(read(R/'cases.json'))==len(read(R/'stands.json'))==200
  with share() as store:
   for k,h in records.items():
    if k.endswith('.pcap'):
     assert store.stat(k)[7]==712800024 and read(Q/('case-'+Path(k).parent.name+'.json'))[k]==h
    else:assert store.sha(k)==h,k
  write(Q/'verify.log',f'{stamp()} verified 200 cases and {len(records)} records. PCAP hashes read back in full at publication, sizes rechecked.\n')
  log('full verification passed')
 if n%10==0:notify(n)
 progress(ids,'finished' if n==200 else 'rendering')
def complete(i):
 for retry in range(3):
  try:
   receive(i)
   break
  except (OSError,tarfile.TarError,EOFError) as e:
   if retry==2:raise
   log('stream retry',i,e)
   time.sleep(10)
   check()
 cleanup(i)
def run():
 prepare()
 ids=[]
 for i in plan:
  if present(Q/f'case-{i}.json'):
   ids.append(i)
   assert present(R/i/'SHA256SUMS')
   cleanup(i)
 if ids:
  assert ids==list(plan)[:len(ids)]
  publish(ids)
  progress(ids,'rendering')
  for n in range(10,min(len(ids)+1,200),10):notify(n)
  if len(ids)==200:
   done(ids)
   return
 else:
  progress(ids,'first sample')
  while sp.run(['systemctl','--user','is-active','--quiet','vdgs-fleet200-101']).returncode==0:time.sleep(5)
  work('101')
  complete('101')
  ids.append('101')
  done(ids)
 if len(ids)==1 and not present(Q/'pilot-approved'):
  progress(ids,'awaiting first sample review')
  while not present(Q/'pilot-approved'):time.sleep(5)
  progress(ids,'rendering')
 with ThreadPoolExecutor(max_workers=2) as executor:
  pending={}
  for start in range((len(ids)//10)*10,200,10):
   if start==60:
    while not present(Q/'cargo-approved'):time.sleep(10)
   chunk=list(plan)[max(start,len(ids)):start+10]
   for pos,i in enumerate(chunk):
    for j in chunk[pos:pos+2]:
     if j not in pending:pending[j]=executor.submit(work,j)
    pending.pop(i).result()
    if pos+2<len(chunk):
     other=chunk[pos+2]
     if other not in pending:pending[other]=executor.submit(work,other)
    complete(i)
    ids.append(i)
    done(ids)
if __name__=='__main__':
 check()
 lock=open(f'/run/user/{os.getuid()}/vdgs-{B}.lock','w')
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 plan=read(Q/'locked.json')
 try:run()
 except Exception:
  traceback.print_exc()
  check()
  write(Q/'exception.log',stamp()+'\n'+traceback.format_exc())
  raise
