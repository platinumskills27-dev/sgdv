from pathlib import Path
import numpy as np,json,sys
p=Path(sys.argv[1])
t=Path('/dev/shm/ZHEC_MastPilot_20261228')
v=np.load(t/'test.npz')
names=json.loads((t/'scene.json').read_text())[0]
m=np.isin(v['obj'],[i for i,n in enumerate(names) if n.startswith('VDGS_Mast_')])
assert (v['r'][m,0]<0).all()
raw=np.memmap(p,mode='r',dtype='u1',offset=24,shape=(900,900,880))
out={}
for i,n in enumerate(names):
 if not n.startswith('VDGS_Mast_'):continue
 ids=np.flatnonzero(v['obj']==i)
 if not len(ids):continue
 d=v['dist'][ids]
 packet=ids//256
 off=72+386*((ids//128)%2)+3*(ids%128)
 r=raw[:,packet,off].astype('uint16')+256*raw[:,packet,off+1].astype('uint16')
 counts=(r>0).sum(1)
 assert np.all(r[:,d<.3]==0) and (d.min()<.3 or counts.min()>0)
 out[n]=dict(beams=int(len(d)),range_m=[float(d.min()),float(d.max())],valid_per_frame_min_max=[int(counts.min()),int(counts.max())],total_returns=int(counts.sum()))
assert 'VDGS_Mast_pole' in out and 'VDGS_Mast_arm' not in out
old=json.load(open('/tmp/zhec0001view/work/0001/gt.json'))
new=json.load(open(t/'params.json'))
assert [k for k in new if old[k]!=new[k]]==['mast']
out.update(changed_gt_fields=['mast'],frames=900,forward_mount_beams=0)
print(out)
(t/'mount-check.json').write_text(json.dumps(out,indent=2))
