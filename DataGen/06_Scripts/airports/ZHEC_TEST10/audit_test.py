from review_test import *
def audit(i):
 guard(M)
 start=time.monotonic()
 dest=Q/f'readback-{i}.json'
 if dest.is_file():return
 while not (Q/f'video-{i}.json').is_file():
  if time.monotonic()-start>1200:raise TimeoutError(i)
  time.sleep(4)
 hashes=get(Q/f'ingest-{i}.json')| get(Q/f'video-{i}.json')['preview']
 assert set(hashes)=={str(p.rel()) for c in ['Cal','Reg','CONFIG','GT'] for p in (M/c/B/i).rglob('*') if p.is_file()}
 expected={s[66:]:s[:64] for s in (M/'Reg'/B/i/'SHA256SUMS').read_text().splitlines()}
 assert len(expected)==8 and all(hashes[k]==v for k,v in expected.items())
 sizes={}
 for k,h in hashes.items():
  p=M/k
  assert p.is_file() and digest(p)==h,k
  sizes[k]=p.stat().st_size
 assert sizes[f'Reg/{B}/{i}/OT128.pcap']==712800024
 write(dest,dict(id=i,files=len(sizes),bytes=sum(sizes.values()),video_bytes=sum(n for name,n in sizes.items() if name.endswith('.mp4')),checked=now(),result='SHA256 OK',manifest_sha256=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()))
 print(now(),i,len(sizes),sum(sizes.values()),flush=True)
if __name__=='__main__':
 for i in get(A/'planned.json'):audit(i)
