from movie import *
from collections import Counter
import re
def decode(file,count):
    run=sp.run([str(ff),'-hide_banner','-xerror','-threads','4','-i',file,'-vf','scale=384:216:flags=area','-fps_mode','passthrough','-f','framemd5','-'],check=True,capture_output=True)
    info=run.stderr.decode().split('Stream mapping:')[0]
    assert all(key in info for key in ['1920x1080','30 fps','Video: h264','00:00:30.00' if count==900 else '00:01:30.00'])
    data=[line.split(',') for line in run.stdout.decode().splitlines() if not line.startswith('#')]
    assert len(data)==count and all(int(a[2])==k and int(a[3])==1 for k,a in enumerate(data))
    return [row[-1].strip() for row in data]
parts=[];out={}
for n in cases:
    name=movie(n)
    import time
    while n+" 900" not in Path("verify/render.log").read_text() or not Path(name).exists():time.sleep(1)
    time.sleep(1)
    report=list(csv.DictReader(open(f'verify/{n}/frames.csv')))
    assert len(report)==900
    for row,(group,f) in zip(report,frames(n),strict=True):
        g=f['guide']
        assert row['screen']==g['screen']['template'] and int(row['scan'])==f['scan']
        for key in ['lateral_pilot','distance_raw_m']:
            assert (float(row[key]) if row[key] else None)==g[key]
    assert Counter(r['screen'] for r in report)==group['stats']['screens']
    assert sum(bool(r['distance_raw_m']) for r in report)==group['stats']['contact']
    assert not report[-1]['rgb_frame'] and not report[-1]['distance_raw_m']
    digests=decode(name,900)
    parts.extend(digests)
    start=group['start']
    assert report[start]['screen']=='GUIDE'
    sp.run([str(ff),'-v','error','-ss',str(start/30),'-i',name,'-frames:v','1','-s','1152x648','-q:v','2','-y',f'verify/{n}/encoded.jpg'],check=True)
    out[name]=dict(sha=sha(Path(name).read_bytes()),duration=30,cover=start/30)
    print(n,'verified',start,group['stats']['screens'],flush=True)
while not Path(merged).is_file():time.sleep(1)
time.sleep(1)
assert decode(merged,2700)==parts
out[merged]=dict(sha=sha(Path(merged).read_bytes()),duration=90,cover=60+out[movie('0010')]['cover'])
for stem in (*cases,'VDGS_ZHEC_3cases_90s'):
    receipt=json.loads(Path('../receipts/videos-2117',stem+'.json').read_bytes())
    assert sha(Path(receipt['file']).read_bytes())==receipt['sha']
for line in Path('../AVFusion_3cases/verification/sha256.txt').read_text().splitlines():
    h,path=line.split()
    assert sha((Path('../AVFusion_3cases')/path).read_bytes())==h
print('2700 frames verified in order. Prior originals and AVFusion files verified unchanged.',flush=True)
Path('verify/validated.json').write_text(json.dumps(out,indent=2))
