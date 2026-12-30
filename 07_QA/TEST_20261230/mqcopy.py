from common import *
assert not dst.exists()
put(tmp/'selected.json',(j/'selected.json').read_bytes())
def copy(k):
 p=src/k
 target=tmp/k
 s=network.client();h=hashes[k]
 if target.exists():
  assert s.sha(target.rel())==h
  return
 class Reader:
  def __init__(self):self.blocks=s.read(p.rel())
  def read(self,n):return next(self.blocks,b'')
 r=Reader()
 try:s.put(target.rel(),r,h)
 finally:r.blocks.close()
 assert target.stat().st_size==p.stat().st_size
t=time.time();hashes={};chunks={}
for a in samples:
 i=a['id'];ing=qa/f'ingest-{i}.json'
 h=rd(ing)
 actual={str(p.relative_to(src)) for category in ('Cal','GT','Reg','CONFIG') for p in (src/category/b/i).rglob('*') if p.is_file()}
 assert actual==set(h),(actual-set(h),set(h)-actual)
 for k in h:assert Path(k).parts[1:3]==(b,i)
 for x in (ing,qa/f'case-{i}.json'):h[str(x.relative_to(src))]=hashlib.sha256(x.read_bytes()).hexdigest()
 hashes.update(h);chunks[i]=h
(j/'original_hashes.json').write_text(dump(hashes))
def single(i):
 for k in sorted(chunks[i],key=lambda x:not x.endswith('.pcap')):copy(k)
 print(i,len(chunks[i]),'verified',round(time.time()-t,1),flush=True)
with cf.ThreadPoolExecutor(2) as pool:
 list(pool.map(single,chunks))
print('complete',len(hashes),sum((tmp/f).stat().st_size for f in hashes))
