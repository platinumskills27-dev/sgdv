from pathlib import Path
import sys,json,hashlib
from contextlib import closing
sys.path.insert(0,'../../Dispatch')
from share import Share
with closing(Share()) as s:
 for n in ['0002','0005','0010']:
  audit=json.loads(Path('../logs',n+'.json').read_bytes())
  root=Path('verify')/n;root.mkdir(exist_ok=True)
  for filename,(h,b) in audit['files'].items():
   if not (filename.endswith('.js') or filename in ['decision.done.json.gz','results.jsonl.gz','calibration.json.gz','decisions.jsonl.gz','infer.done.json.gz']):continue
   path=root/filename
   blob=path.read_bytes() if path.is_file() else b''.join(s.read(Path('ZHEC/Site/vdgs/Trial29_20261229/data')/n/filename))
   assert len(blob)==b and hashlib.sha256(blob).hexdigest()==h
   if not path.exists():path.write_bytes(blob)
  print(n,audit['group']['stats'],flush=True)
