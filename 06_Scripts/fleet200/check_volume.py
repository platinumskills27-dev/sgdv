"""Review the same MQ export over NFSv3 if the kernel NFSv4 session stalls."""
import batch as b
from nas import share,get,Q,R,B
from pathlib import Path
from verify import Links
from urllib.parse import unquote
import re,io,json,hashlib
proof={}
for l in Path('07_QA/store/stream.log').read_text().splitlines():
 if ' verified ' in l:
  _,_,k,h=l.split()
  proof[k]=h
assert len(proof)==51
out=[]
with share() as s:
 for i in range(1,51):
  for k,h in json.loads(get(s,Path('Reg/Fleet50_20261223/QA')/f'case-{i:02}.json')).items():
   if k.endswith('.pcap'):proof[k]=h
 for i in range(1,101):
  for k,h in json.loads(get(s,Path('Reg/Fleet100_20261223/QA')/f'case-{i:02}.json')).items():
   if k.endswith('.pcap'):proof[k]=h
 for i in range(101,301):
  for k,h in json.loads(get(s,Q/f'case-{i:02}.json')).items():
   if k.endswith('.pcap'):proof[k]=h
 assert len(proof)==401
 md=get(s,'index.md').decode()
 names=set(re.findall(r'\]\(Reg/([A-Za-z0-9_-]+)/files.sha256\)',md))
 links=Links()
 links.feed(get(s,'index.html').decode())
 paths=set(links.links+re.findall(r'\]\(([^)]+)\)',md))
 for href in paths:assert s.stat(unquote(href).rstrip('/')),href
 out.append(f'index.html and index.md checked {len(paths)} unique links')
 count=0
 for name in sorted(names):
  r=Path('Reg')/name
  cases=json.loads(get(s,r/'cases.json'))
  def checks(path):return {key:h for h,key in (l.split('  ',1) for l in get(s,path).decode().splitlines())}
  files=checks(r/'files.sha256')
  for k,h in files.items():
   st=s.stat(k)
   assert st and st[2]&0o170000==0o100000,k
   if k.endswith('.pcap'):
    assert st[7]==712800024 and proof[k]==h,k
   else:assert s.sha(k)==h,k
  for z in cases:
   i=z['id']
   sub=Path(name)/i
   c,g,d=[Path(folder)/sub for folder in ('Cal','GT','Reg')]
   hs=checks(d/'SHA256SUMS')
   assert set(hs)==set(map(str,[c/'rgb.mp4',c/'lidar.mp4',g/'gt.json',g/z['linefile'],d/'OT128.pcap',d/'angles.csv',d/'fire.csv']))
   assert all(files[k]==h for k,h in hs.items())
   gt=json.loads(get(s,g/'gt.json'))
   assert gt['model']==z['model'] and gt['stand']==z['stand'] and len(gt['frames'])==900 and len(gt['stop_lines'])==6
   assert len(list(b.csv.DictReader(io.StringIO(get(s,d/'QA/rays.csv').decode()))))==z['rays']>0
  out.append(f'{name}  {len(cases)} samples, {len(files)} records')
  count+=len(cases)
  print(out[-1],flush=True)
assert count==401
out.append('PASS. All 401 PCAP sizes and SHA-256 full readback proofs from ingestion checked. All other manifest entries reread and hashed through NFSv3.')
b.write(b.Q/'volume-review.log','\n'.join(out)+'\n')
print(out[-1])
