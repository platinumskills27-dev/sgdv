"""Publish one validated batch to ~/MQ/VDGS/ZBAA, then refresh the catalogue."""
from layout import layout,digest,ROOT,Q
from pathlib import Path
import json,io,shutil,os,uuid,sys,subprocess as sp,hashlib,re
from pcap import guard,BASE
def put(rel,source,h,update=False):
 dst=BASE/rel
 if dst.is_symlink() or BASE not in dst.resolve().parents:raise ValueError(dst)
 if dst.exists():
  if digest(dst)==h:return
  if not update:raise FileExistsError(dst)
 dst.parent.mkdir(parents=True,exist_ok=True)
 temp=dst.with_name('.publish-'+uuid.uuid4().hex+'.part')
 try:
  with temp.open('xb') as f:
   if isinstance(source,bytes):f.write(source)
   else:
    with source.open('rb') as original:shutil.copyfileobj(original,f,2**20)
   f.flush();os.fsync(f.fileno())
  if digest(temp)!=h:raise IOError('Verification failed '+str(dst))
  if update:temp.replace(dst)
  else:os.link(temp,dst)
 finally:temp.unlink(missing_ok=True)
def stage(batch,writer=put):
 files,cases,checks=layout(batch)
 checks={k:v for k,v in checks.items() if k.suffix=='.pcap'}
 for dst,p in sorted(files.items()):
  h=digest(p);writer(dst,p,h);checks[dst]=h
 print(batch,'validated',len(files),'files, plus',len(cases),'captures',flush=True)
 return checks,cases
def index_batch(batch,checks,cases):
 for c in cases:
  f=BASE/'Reg'/batch/c['id']/'OT128.pcap'
  if not f.is_file() or f.stat().st_size!=712800024:raise IOError(f)
 manifest=''.join(f'{h}  {path}\n' for path,h in sorted(checks.items())).encode()
 put(Path('Reg')/batch/'files.sha256',manifest,digest(manifest))
 blob=json.dumps(cases,indent=2,ensure_ascii=False).encode()
 put(Path('Reg')/batch/'cases.json',blob,digest(blob))
def main():
 guard()
 if not sys.argv[1:]:sys.exit('用法 python3 06_Scripts/store/publish.py 批次名 [批次名...]')
 for batch in sys.argv[1:]:
  if not re.fullmatch('[a-zA-Z0-9_-]+',batch):raise ValueError(batch)
  for script in ['fetch.py','pcap.py']:sp.run([sys.executable,Path(__file__).with_name(script),batch],check=True)
  index_batch(batch,*stage(batch))
 sp.run([sys.executable,Path(__file__).with_name('catalog.py')],check=True)
if __name__=='__main__':main()
