from ready import *
import threading
worker='06_Scripts/airports/ZHEC346'
def remote(cmd,**kw):
 return sp.run(['wellocean','set -e; cd ~/mingqi_workspace/VDGS; '+cmd],check=True,**kw)
def render(i):
 guard(root(i))
 print(now(),'compute',i,flush=True)
 remote('bash '+worker+'/worker.sh '+i,timeout=1200)
def qpath(i):return root(i)/'Reg'/B/'QA'
def receipt(i):return qpath(i)/f'case-{i}.json'
def cleared(i):
 assert i.isdecimal() and len(i)==3 and receipt(i).exists() and (qpath(i).parent/i/'READY.json').is_file()
 remote(f'cd {ram}; test "$(findmnt -no FSTYPE -T .)" = tmpfs; flock -n {i}.lock rm -r -- {i} work/{i} || test ! -e {i} -a ! -e work/{i}')
def record(i):
 q=qpath(i)
 assert (q.parent/i/'READY.json').exists()
 write(q/'progress.json',dict(batch=B,latest=int(i),total=250,disk='sdb3' if root(i)==D else 'MQ',updated=now()))
def run():
 assert __debug__ and (D/'Reg'/B/'QA/cargo-approved').exists()
 lock=open('/run/user/'+str(os.getuid())+'/z346-generation.lock','a')
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 groups={}
 for r in [D,M]:
  guard(r)
  q=r/'Reg'/B/'QA'
  assert digest(q/'locked.json')==(q/'lock.sha256').read_text().split()[0]
  groups.update(get(q/'locked.json'))
 assert list(groups)==[f'{j:03}' for j in range(1,251)]
 assert [z['seed'] for z in groups.values()]==list(range(261224601,261224851))
 assert all(z['sensor_sha256']==digest(A/'handoff.json') for z in groups.values())
 remote('sha256sum -c -',input=(q/'scene.sha256').read_bytes())
 remote(f'cd {ram}; sha256sum -c lock.sha256; test -s static/depth.npy -a -s static/background.png')
 assert json.loads(remote(f'cat {ram}/locked.json',capture_output=True).stdout)==groups
 pending=[]
 for i in groups:
  if receipt(i).is_file():
   assert not pending
   if not (qpath(i).parent/i/'READY.json').is_file():ready(i)
  else:pending.append(i)
 if pending:
  prev=f'{int(pending[0])-1:03}'
  if int(prev)>0:
   record(prev)
   if remote(f'if test -d {ram}/{prev}; then echo yes;fi',capture_output=True).stdout:cleared(prev)
 with cf.ThreadPoolExecutor(1) as pool:
  job=pool.submit(render,pending[0]) if pending else None
  for j,i in enumerate(pending):
   job.result()
   if j+1<len(pending):job=pool.submit(render,pending[j+1])
   receive(i);ready(i);record(i);cleared(i)
 print(now(),'GENERATION COMPLETE',flush=True)
if __name__=='__main__':run()
