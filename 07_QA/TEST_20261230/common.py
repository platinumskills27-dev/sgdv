import os,json,hashlib,io,time,concurrent.futures as cf
from pathlib import Path
import share,network
share.ROOT=Path('/VDGS')
network.M=network.M.parent
D=network.M;src=D/'ZHEC';b=os.environ['B'];j=Path(os.environ['J'])
tmp=D/'.test10-staging-20261230';dst=D/'TEST数据';qa=src/'Reg'/b/'QA'
rd=lambda p:json.loads(p.read_bytes())
pick=rd(j/'selected.json');samples=pick['samples']
assert D==Path(os.environ['D']) and D.space()>12000000000 and 'mq.internal:/volume1/MQ '+str(D.parent)+' nfs' in Path('/proc/mounts').read_text()
def put(p,data,replace=False):
 if isinstance(data,str):data=data.encode()
 h=hashlib.sha256(data).hexdigest()
 if p.exists() and p.read_bytes()==data:return
 assert replace or not p.exists()
 network.client().put(p.rel(),io.BytesIO(data),h,replace)
 assert p.read_bytes()==data
def dump(d):return json.dumps(d,indent=2,ensure_ascii=False)+'\n'
