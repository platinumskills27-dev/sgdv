"""Fetch validation evidence only. Renderer caches, raw frames and segments stay on wellocean."""
import hashlib,sys,os,re,tarfile,subprocess as sp,shlex,shutil,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def fetch(b):
 if not re.fullmatch('[a-zA-Z0-9_-]+',b):raise ValueError(b)
 tmp=ROOT/'07_QA/store/remote';tmp.mkdir(parents=True,exist_ok=True)
 src='Pilot518' if b=='Pilot_A380_G518' else b
 cmd=f"""set -e; cd ~/mingqi_workspace/VDGS; test -d 07_QA/{src}
 (find 07_QA/{src} -maxdepth 2 -type f \\( -name '*.log' -o -name 'case' -o -name 'scene.json' -o -name 'precision.json' -o -name 'secondary.json' -o -name 'rays.csv' -o -name 'receipts.csv' -o -name 'locked.json' -o -name 'lock.sha256' \\) -print0
 find 08_Exports/{b} -maxdepth 2 -name SHA256SUMS -print0) | tar czf - --null -T -"""
 with sp.Popen(['wellocean',cmd],stdout=sp.PIPE) as p:
  with tarfile.open(fileobj=p.stdout,mode='r|gz') as tf:
   for m in tf:
    rel=Path(m.name)
    if not m.isfile() or '..' in rel.parts or rel.parts[:2] not in [('07_QA',src),('08_Exports',b)]:raise ValueError(m.name)
    dst=tmp/rel;dst.parent.mkdir(parents=True,exist_ok=True)
    data=tf.extractfile(m).read()
    if len(data)!=m.size:raise ValueError(m.name)
    if dst.exists() and dst.read_bytes()!=data:raise FileExistsError(dst)
    dst.write_bytes(data)
  if p.wait():raise RuntimeError(b)
 print('QA',b,flush=True)
if __name__=='__main__':
 for b in sys.argv[1:]:fetch(b)
