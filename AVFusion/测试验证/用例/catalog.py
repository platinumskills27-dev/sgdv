"""Rebuild the offline case inventory from MQ. Never load this file during inference."""
import argparse, hashlib, json, os, re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MQ = Path.home()/'MQ'
OUT = Path(__file__).resolve().parent
BATCHES = {'ZBAA':['Fleet30','Fleet50_20261223','Fleet100_20261223','Fleet200_20261223','Pilot_A380_G518','Blind10','Blind10B'],
           'ZHEC':['ZHEC346_20261224','ZHEC_20261224_144326_8c13e9eb','ZHEC_20261224_145656_4f12d958']}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def inspect(folder):
    base = MQ/'VDGS'
    airport,_,batch,*suffix=folder.relative_to(base).parts
    rel=Path(batch,*suffix)
    root=base/airport
    gt=root/'GT'/rel/'gt.json'
    video=root/'Cal'/rel/'rgb.mp4'
    lidar=folder/'OT128.pcap'
    errors=[]
    row=dict(key=str(Path(airport)/rel),errors=errors,alignment=(folder/'Alignment/extrinsics.json').is_file())
    try:
        hashes={Path(parts[1]).name:parts[0] for line in (folder/'SHA256SUMS').read_text().splitlines() if len(parts:=line.split())==2}
        for f in [video,lidar,gt,folder/'angles.csv',folder/'fire.csv']:
            if f.stat().st_size==0: errors.append('empty '+f.name)
            if not re.fullmatch('[a-f0-9]{64}',hashes.get(f.name,'')): errors.append('manifest '+f.name)
            elif f.suffix not in ('.mp4','.pcap') and sha(f.read_bytes())!=hashes[f.name]: errors.append('hash '+f.name)
        if lidar.stat().st_size!=24+900*900*880: errors.append('pcap size')
        row.update(pcap=hashes.get(lidar.name),rgb=hashes.get(video.name),gt=hashes.get(gt.name))
        if not batch.startswith('Blind'):
            data=json.loads(gt.read_bytes())
            frames=data['frames']
            if len(frames)!=900 or any(f['frame']!=i or abs(f['t_s']-.1*i)>1e-5 for i,f in enumerate(frames)): errors.append('timeline')
            row.update(model=data['model'],stand=str(data['stand']),asset=data.get('source',''),seed=data.get('seed'),
                trajectory=sha(json.dumps([f['stand_pose'] for f in frames]).encode()))
    except (OSError,ValueError,KeyError,TypeError) as e:
        errors.append(str(e))
    return row

def catalog(airport):
    if not os.path.ismount(MQ): raise RuntimeError('MQ not mounted')
    folders=[]
    for batch in BATCHES[airport]:
        parent=MQ/'VDGS'/airport/'Reg'/batch
        dirs=[parent] if batch.startswith('Pilot') else sorted(x for x in parent.iterdir() if x.name.isdigit() and x.is_dir())
        if not dirs: raise RuntimeError(batch)
        folders.extend(dirs)
    with ThreadPoolExecutor(6) as pool: rows=list(pool.map(inspect,folders))
    print(airport,len(rows),Counter(err for r in rows for err in r['errors']),Counter(r.get('model') for r in rows))
    print('alignment',sum(r['alignment'] for r in rows))
    path=OUT/(airport+'.jsonl')
    tmp=path.with_suffix('.tmp')
    tmp.write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in rows))
    tmp.replace(path)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('airport',choices=BATCHES)
    catalog(p.parse_args().airport)
