from delivery import *
os.environ['PATH']=str(Path.home()/'.local/bin')+':'+os.environ['PATH']
q=M/'Reg'/B/'QA'
def remote(cmd):
 sp.run(['wellocean','set -eu; cd ~/mingqi_workspace/VDGS; '+cmd],check=True,timeout=1800)
def worker(i):
 guard(M)
 print(now(),'worker',i,flush=True)
 remote(f'bash 06_Scripts/airports/ZHEC_TEST10/worker.sh {i}')
 return i
cleanup="""
from pathlib import Path
import json,sys,subprocess
root=Path('/dev/shm/ZHEC_TEST10_20261228')
i=sys.argv[1]
assert i in json.load(open(root/'locked.json')) and root.resolve()==root
d=root/'work'/i
if d.exists():
 assert json.load(open(d/'verified.json'))['id']==i
 subprocess.run(['sha256sum','--quiet','-c','SHA256SUMS'],cwd=d,check=True)
 for f in (root/i,d):
  if not f.exists():continue
  assert f.resolve().is_relative_to(root) and all(p.is_file() and not p.is_symlink() for p in f.iterdir())
  for p in f.iterdir():p.unlink()
  f.rmdir()
"""
def commit(i):
 if not (q/f'ingest-{i}.json').is_file():receive(i)
 files=get(q/f'ingest-{i}.json')
 assert f'Reg/{B}/{i}/OT128.pcap' in files and (M/'Reg'/B/i/'OT128.pcap').stat().st_size==712800024
 remote(f"python3 - {i} <<'PY'\n{cleanup}\nPY")
 write(q/'progress.json',dict(batch=B,dataset_split='TEST',total=10,automated=int(i),state='reviewing',updated=now()))
if __name__=='__main__':
 guard(M)
 jobs=list(get(A/'planned.json'))
 assert jobs==[f'{n:04}' for n in range(1,11)]
 with cf.ThreadPoolExecutor(1) as pool:
  prev=None
  for i in jobs:
   if (q/f'ingest-{i}.json').is_file():
    commit(i)
    continue
   cur=pool.submit(worker,i)
   if prev:commit(prev)
   prev=cur.result()
  if prev:commit(prev)
