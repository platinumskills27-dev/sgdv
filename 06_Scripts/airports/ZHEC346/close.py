from index import *
import numpy as np
def verify(i,spec):
 R=root(i);guard(R);reg=R/'Reg'/B/i;q=reg.parent/'QA';a=reg/'Alignment';cal=R/'Cal'/B/i;gt=R/'GT'/B/i
 row,refs=collect(R,i,spec)
 assert len(refs)==len(set(refs))==1+2*(int(i)%10==0)
 v=get(a/'verified.json');e=get(a/'extrinsics.json');receipt=get(a/'receipt.json')
 assert all([v['alignment_sha256']==receipt['alignment_sha256'],v['valid_returns']==row['points'],v['fps']==10,len(e['markings'])==4])
 original=get(q/f'case-{i}.json')
 hashes={str(R/name):h for name,h in original.items()}
 hashes.update({str(a/fn):v[what+'_sha256'] for fn,what in [('mapping.u32','mapping'),('frames.csv','frames'),('extrinsics.json','extrinsics')]})
 hashes[str(cal/'alignment.mp4')]=v['alignment_sha256']
 sha={};nbytes=0
 for folder in (reg,cal,gt):
  for f in folder.rglob('*'):
   if not f.is_file():continue
   assert not f.name.startswith('.') and '.part.' not in f.name and not f.is_symlink(),str(f)
   name=str(f.relative_to(R));nbytes+=f.stat().st_size
   if f.name=='OT128.pcap':
    assert f.stat().st_size==712800024
    sha[name]=hashes.pop(str(f)) # verified by full readback on upload
   else:
    sha[name]=digest(f)
    if str(f) in hashes:assert sha[name]==hashes.pop(str(f)),name
 assert not hashes,hashes
 with (a/'frames.csv').open() as f:frames=list(csv.DictReader(f))
 assert len(frames)==900
 arr=np.frombuffer((a/'mapping.u32').read_bytes(),dtype='<u4').reshape(-1,2)
 assert len(arr)==v['rgb_mapped']
 offset=0
 for j,f in enumerate(frames):
  assert int(f['frame'])==j and float(f['seconds'])==j/10 and int(f['pair_offset'])==offset
  assert int(f['sweep_start_us'])==int(frames[0]['sweep_start_us'])+100000*j
  n=int(f['rgb_count']);x,y=arr[offset:offset+n].T
  assert len(x)==n and 0<n<=int(f['in_view'])<=int(f['valid_returns'])
  assert x.max()<230400 and y.max()<4096*3000 and (x[1:]>x[:-1]).all()
  offset+=n
 assert offset==len(arr)
 if int(i)%10==0:
  for name in ['rgb','lidar']:
   assert get(q/f'feishu-{i}-{name}.json')['source_sha256']==sha[str((cal/(name+'.mp4')).relative_to(R))]
 g=get(gt/'gt.json')
 assert g['sensor_sha256']==digest(A/'handoff.json')==spec['sensor_sha256']
 trajectory=hashlib.sha256(json.dumps([f['stand_pose'] for f in g['frames']]).encode()).hexdigest()
 out=dict(id=i,trajectory_sha256=trajectory,verified_at=now(),byte_count=nbytes,sha256=sha,receipts=refs,points=v['valid_returns'],mapped=offset,rays=row['rays'])
 write(q/f'audit-{i}.json',out)
 print(now(),'audited',i,offset,flush=True)
def finish(R,plan):
 reg=R/'Reg'/B;gt=R/'GT'/B;q=reg/'QA'
 while not (reg/'status.json').is_file() or get(reg/'status.json')['feishu']!=len(plan)*6//5:time.sleep(15)
 assert list(plan)==[v['id'] for v in get(reg/'cases.json')]
 assert digest(gt/'handoff.json')==digest(A/'handoff.json')
 reports=[];sha={};rows=[];refs=[]
 for i in plan:
  v=get(q/f'audit-{i}.json');reports.append(v);refs.extend(v['receipts'])
  sha.update(v['sha256'])
  r=get(reg/i/'Alignment/extrinsics.json')
  rows.append([i,*errors(r)])
  for cat in ['Reg','Cal','GT']:
   assert (R/cat/B/i).is_dir()
 assert len({v['trajectory_sha256'] for v in reports})==len(reports)
 assert len(set(refs))==len(refs)==len(plan)*6//5
 data=io.StringIO();w=csv.writer(data);w.writerow(['id','estimated_minus_fixed_x_m','dy_m','dz_m','position_norm_m','rotation_deg']);w.writerows(rows)
 write(gt/'estimation_errors.csv',data.getvalue())
 stats=dict(groups=len(plan),range=[min(plan),max(plan)],volume='sdb3' if R==D else 'MQ',batch=B,points=sum(v['points'] for v in reports),mapped=sum(v['mapped'] for v in reports),rays=sum(v['rays'] for v in reports),case_bytes=sum(v['byte_count'] for v in reports),video_files=3*len(plan),receipts=len(refs),pcap_bytes_each=712800024,sha256='PCAP read back at ingestion. Remaining group files read back after delivery.',updated=now())
 write(q/'complete.json',stats)
 for cat in ['Reg','Cal','GT']:
  folder=R/cat/B
  assert {p.name for p in folder.iterdir() if p.is_dir() and p.name.isnumeric()}==set(plan)
  for f in folder.rglob('*'):
   if not f.is_file() or f==reg/'files.sha256':continue
   k=str(f.relative_to(R))
   if k not in sha:
    assert not f.name.startswith('.') and '.part.' not in f.name,str(f)
    sha[k]=digest(f)
 write(reg/'files.sha256',''.join(f'{h}  {p}\n' for p,h in sorted(sha.items())))
 print(now(),'COMPLETE',stats,flush=True)
if __name__=='__main__':
 lock=open(A/'.close.lock','a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 for R in [D,M]:
  guard(R);reg=R/'Reg'/B;q=reg/'QA'
  plan=get(q/'locked.json')
  for i in plan:
   if (q/f'audit-{i}.json').is_file():continue
   while not (reg/i/'Alignment/receipt.json').is_file() or (int(i)%10==0 and not (q/f'feishu-{i}-lidar.json').exists()):time.sleep(12)
   verify(i,plan[i])
  if not (reg/'files.sha256').is_file():finish(R,plan)
