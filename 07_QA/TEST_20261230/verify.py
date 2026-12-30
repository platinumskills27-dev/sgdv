from common import *
import re
train=(dst/'train.txt').read_text().splitlines()
test=(dst/'test.txt').read_text().splitlines()
split=rd(dst/'split.json')
assert train==split['train_ids'] and test==split['test_ids']
assert not set(train)&set(test) and len(test)==len(set(test))==10
assert len(train)+10==rd(j/'split_snapshot.json')['accepted']
assert all((D/f).read_bytes()==(j/f).read_bytes() for f in ['index.md','index.html'])
files={str(p.relative_to(dst)):p.stat().st_size for p in dst.rglob('*') if p.is_file()}
m={r:h for h,r in (line.split(None,1) for line in (dst/'files.sha256').read_text().splitlines())}
assert set(files)==set(m)|{'files.sha256'} 
empty=[k for k,n in files.items() if n==0]
assert all(k.endswith(('/QA/cache.log','/QA/laser.log')) and m[k]==hashlib.sha256(b'').hexdigest() and (src/k).stat().st_size==0 for k in empty)
print(len(empty),'original zero-byte logs confirmed')
assert all(m[k]==v for k,v in rd(j/'original_hashes.json').items())
for i in test:
 base=f'Reg/{b}/{i}/OT128.pcap'
 assert (src/base).stat().st_size==files[base]==712800024
 assert rd(qa/f'ingest-{i}.json')[base]==m[base]
for ext in ['/OT128.pcap','/rgb.mp4','/lidar.mp4','/config.json','/gt.json','/lines.csv','/verified.json']:
 assert sum(p.endswith(ext) for p in files)==10
print('Verified files, bytes, test IDs, training count',len(files),sum(files.values()),test,len(train))
print(rd(qa/'progress.json'))
print([p.name for p in D.iterdir()])
