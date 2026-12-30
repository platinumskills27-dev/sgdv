from pathlib import Path
from contextlib import closing
import sys,hashlib
sys.path.insert(0,'../../Dispatch')
from share import Share
with closing(Share()) as s:
 for n in ('0002','0005','0010'):
  dst=Path('verification')/n
  dst.mkdir(exist_ok=True)
  for folder,files in [('ZHEC/Site/vdgs/Trial29_20261229/data',('results.jsonl.gz','infer.done.json.gz','case.json.gz','plan.json.gz','calibration.json.gz','decisions.jsonl.gz')),('ZHEC/Cal/ZHEC_TEST10_20261228',('rgb_720p.mp4','lidar.mp4'))]:
   for file in files:
    remote=Path(folder)/n/file
    local=dst/file
    if not local.exists():
     data=b''.join(s.read(remote))
     assert len(data)==s.stat(remote)[7]>0
     local.write_bytes(data)
    print(remote,hashlib.sha256(local.read_bytes()).hexdigest(),flush=True)
