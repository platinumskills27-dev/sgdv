import os,sys,hashlib,json,argparse,shutil,subprocess as sp,io,tarfile,secrets,datetime,fcntl
from pathlib import Path
from preflight import plan
from stand_paths import STAND_LIBRARY as lib, WORKSPACE as V
A=Path(__file__).resolve().parent
assert __debug__
def sha(p):
 with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def put(p,x):
 tmp=p.with_suffix('.tmp-'+secrets.token_hex(4));tmp.write_text(x if isinstance(x,str) else json.dumps(x,indent=2,ensure_ascii=False)+'\n');tmp.replace(p)
def load(p):return json.loads(p.read_bytes())
def run(cmd,**kw):return sp.run(['wellocean','set -eu; cd ~/mingqi_workspace/VDGS; '+cmd],check=True,**kw)
def state(x,**kw):put(Q/'progress.json',dict(airport='ZHEC',batch=B,state=x,**kw));print(x,kw,flush=True)
def status():
 info=load(Q/'progress.json')
 if info['state']=='running':
  run(f'cd {ram}; tail -6 worker.log; if test -f result; then cat result; else ls 01/frames 2>/dev/null|wc -l;fi')
 print(json.dumps(info))
def start(model):
 assert shutil.disk_usage(R).free>3e9
 frozen={'01':plan(secrets.randbelow(800000000)+100000000,model)}
 for d in ['Reg','GT','Cal']:(R/d/B).mkdir()
 Q.mkdir()
 put(Q/'locked.json',frozen);put(Q/'lock.sha256',sha(Q/'locked.json')+'  locked.json\n')
 put(Q/'stand-input.sha256',sha(lib)+'  stand_library.json\n')
 put(Q/'scene.sha256',sha(V/'05_Models/ZHEC/ZHEC.blend')+'  05_Models/ZHEC/ZHEC.blend\n')
 state('prepared')
def launch():
 assert sha(lib)==(Q/'stand-input.sha256').read_text().split()[0]
 assert sha(Q/'locked.json')==(Q/'lock.sha256').read_text().split()[0]
 code=io.BytesIO()
 with tarfile.open(fileobj=code,mode='w') as tar:
  for n in 'mast.py base.py clearance.py export.py render.py scan.py validate.py inspect_rays.py precision.py certify.py worker.sh pipeline.sh run.sh start.sh go.sh video.sh'.split():
   b=(A/n).read_text().replace('ZHEC_BATCH',B).replace('06_Scripts/airports/ZHEC',f'06_Scripts/airports/ZHEC/{B}')
   b=b.replace('parent.parent.parent/"pilot','parent.parent.parent.parent/"pilot').replace('parent.parent.parent/"blind10b','parent.parent.parent.parent/"blind10b')
   t=tarfile.TarInfo(n);t.size=len(b.encode());tar.addfile(t,io.BytesIO(b.encode()))
 put(Q/'worker.sha256',hashlib.sha256(code.getvalue()).hexdigest()+'  runner.tar\n')
 run('sha256sum -c -',input=(Q/'scene.sha256').read_bytes())
 run(f'test "$(findmnt -no FSTYPE -T /dev/shm)" = tmpfs; mkdir -p -m700 {ram} {worker}; tar xf - -C {worker}',input=code.getvalue())
 run(f'cd {ram}; cat >locked.json; echo "{(Q/"lock.sha256").read_text().strip()}" >lock.sha256; sha256sum -c lock.sha256',input=(Q/'locked.json').read_bytes())
 cmd=f'bash {worker}/worker.sh 01; rc=$?; echo $rc > {ram}/result; exit $rc'
 run(f"rm -f {ram}/result; nohup bash -c '{cmd}' >> {ram}/worker.log 2>&1 </dev/null & echo $! >{ram}/pid")
 state('running')
def main():
 global B,Q,ram,worker,R
 os.chdir(V)
 p=argparse.ArgumentParser();p.add_argument('action')
 for k in ['airport','batch','id','review']:p.add_argument('--'+k)
 p.add_argument('--model',action='append');p.add_argument('--count',type=int,default=1)
 a=p.parse_args()
 assert a.airport=='ZHEC' and a.count==1 and a.model in (None,['A320-200'],['B757-200F']),'花湖单包支持 105 A320-200 或 307 B757-200F'
 model=a.model[0] if a.model else None
 B=a.batch or datetime.datetime.now().strftime('ZHEC_%Y%m%d_%H%M%S_')+secrets.token_hex(4)
 assert sha(V/'05_Models/ZHEC/ZHEC.blend')==load(Path.home()/'Documents/Blender/Assets/ZHEC/qa/verification.json')['sha256']
 if a.action=='plan':
  x=plan(0,model);print(json.dumps({k:x[k] for k in ('airport','role','stand','model','target_bar')}));return
 # Only batch actions use the delivery store. Planning stays offline.
 from publish_zhec import batch_root
 R=batch_root()
 Q=R/'Reg'/B/'QA';ram='/dev/shm/'+B;worker='06_Scripts/airports/ZHEC/'+B
 if a.action=='status':return status()
 with open('/run/user/%s/vdgs-ZHEC-docking.lock'%os.getuid(),'a') as f:
  fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  print('BATCH',B,flush=True)
  if a.action=='start':start(model);launch();return
  if a.action=='resume':
   if load(Q/'progress.json')['state']=='prepared':return launch()
   if load(Q/'progress.json')['state']!='running':return status()
   rc=run(f'cd {ram}; if test -f result;then cat result;else echo active;fi',capture_output=True,text=True).stdout.strip()
   if rc=='active':return status()
   if rc!='0':return launch()
   from publish_zhec import receive
   receive(B);state('REVIEW',id='01');return
  if a.action=='approve':
   assert a.id=='01' and load(Q/'progress.json')['state']=='REVIEW'
   from publish_zhec import publish
   publish(B,a.review);state('finished',ids=['01'])
if __name__=='__main__':main()
