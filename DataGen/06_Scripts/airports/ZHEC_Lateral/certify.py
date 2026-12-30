from pathlib import Path
import os,sys,csv,json,subprocess,hashlib,math,time
ff=next(Path('02_Tools/vdpk/imageio_ffmpeg/binaries').glob('ffmpeg-linux*'))
base=Path('/dev/shm/ZHEC_Lateral_20261228/work')
def certify(case):
 q=Path('/dev/shm/ZHEC_Lateral_20261228')/case
 o=base/case
 for phase in ['layer','rgb']:
  while not (q/(phase+'.ok')).exists():time.sleep(8)
 if (o/'verified.json').exists() and (o/'verified.json').stat().st_mtime>(q/'layer.ok').stat().st_mtime:return
 meta=json.load(open(o/'gt.json'));assert meta==json.load(open(q/'params.json'))
 spec=json.load(open(q.parent/'locked.json'))[case]
 offset=spec['layout']['stop_lines'][spec['target_bar']-1]['x_m']
 assert meta['model']==spec['model'] and meta['stand']==spec['stand'] and meta['role']==spec['aircraft_role']
 frames=meta['frames'];assert len(frames)==900 and len(meta['stop_lines'])==len(json.load(open(q.parent/'locked.json'))[case]['layout']['stop_lines'])
 assert meta['lidar_to_stand']==json.load(open(q.parent/'mounts.json'))[meta['stand']]['T_stand_from_lidar'] and abs(meta["lidar_to_stand"][1][3])<=3
 assert all(row['t_s']==k/10 and row['frame']==k for k,row in enumerate(frames))
 assert all(f['stand_pose']==[offset,0,0] for f in frames[-40:])
 target,=[i for i in meta['stop_lines'] if i['target']]
 # Evaluate nosewheel contact in the ground plane. The markings have a 15 mm mesh offset.
 def ground_xy(p):
  return [sum(k*v for k,v in zip(axis,[*p,1])) for axis in meta['lidar_to_stand'][:2]]
 x,y=ground_xy(frames[-1]['nosewheel_m']);(a,b),(c,d)=map(ground_xy,target['ends'])
 assert abs(x-offset)<1e-6 and abs(y)<1e-6 and min(b,d)<=y<=max(b,d)
 assert abs((x-a)*(d-b)-(y-b)*(c-a))<1e-6
 drift=max(abs(f['lateral_m']) for f in frames if f['stand_pose'][0]<=meta.get('straight_entry_m',95))
 assert drift<=2
 assert (o/'OT128.pcap').stat().st_size==712800024
 s=(q/'decode.log').read_text().splitlines()[-1];assert s.startswith('points ')
 rays=list(csv.DictReader(open(q/'rays.csv')))
 good=[r for r in rays if r['expected']==r['blender'] and r['error_m'] and abs(float(r['error_m']))<.15]
 extra=json.load(open(q/'secondary.json'));last=json.load(open(q/'precision.json'))
 assert len(extra)==len(rays)-len(good)
 failed=[r for r in rays if r not in good]
 unresolved=[]
 for row,(i,name,d,meas,hist) in zip(failed,extra,strict=True):
  assert (int(row['beam']),row['expected'],row['decoded_m'])==(i,name,meas)
  if not (hist and hist[-1][0]==name and hist[-1][2]>=128 and abs(hist[-1][-1]-float(meas))<.15):
   unresolved.append((i,name,d,meas))
 bad=[]
 for (i,name,d,meas),(beam,ref,decoded,hist) in zip(unresolved,last,strict=True):
  assert (beam,ref,decoded)==(i,d,meas)
  if not (hist and hist[-1][2]>=128 and hist[-1][5]==name and abs(hist[-1][1]-float(meas))<.15):
   bad.append(i)
 assert len(bad)==0,bad
 assert len(rays)>=384 and {r['frame'] for r in rays}=={'0','150','450','899'}
 assert any(r['expected']==meta['source'] for r in good) 
 if meta['apron_type']=='cargo':
  assert meta['support']=='mast'
  assert meta["mast"]["lateral_m"] == meta["mast"]["foot_stand_m"][1] == meta["lidar_to_stand"][1][3]
  assert target['id']==spec['target_bar'] and spec['match_label'] in target['labels'].split()
  hits=meta['mast']['ground_hits']
  assert len(hits)==5 and all(o.startswith('Ramp') and abs(l-7)<.06 for o,l in hits)
  assert meta['mast']['support_hit'][0].startswith('VDGS_Mast_')
  assert all(any(r['expected'].startswith(p) for r in good) for p in ['VDGS_Mast_', 'mast.', 'Ramp','EHU '])
 else:assert meta['role']=='passenger' and any('Jetway' in r['expected'] for r in good)
 with open(o/'lines.csv','w',encoding='utf-8-sig') as f:
  w=csv.writer(f);w.writerow('机位,线号,目标,标注机型,X1_m,Y1_m,Z1_m,X2_m,Y2_m,Z2_m'.split(','))
  w.writerow([meta['stand'],'中心线','','',*sum(meta['centerline'],[])])
  for l in meta['stop_lines']:w.writerow([meta['stand'],l['id'],l['target'],l['labels'],*sum(l['ends'],[])])
 for name in ['rgb','lidar']:
  path=o/(name+'.mp4')
  result=subprocess.run([ff,'-v','error','-xerror','-i',path,'-progress','pipe:1','-f','null','-'],capture_output=True,check=True)
  assert b'frame=900\n' in result.stdout and b'out_time_us=90000000' in result.stdout
  subprocess.run([ff,'-v','error','-y','-ss','80','-i',path,'-frames:v','1','-vf','scale=720:-2',o/(name+'.png')],check=True)
 files=['rgb.mp4','lidar.mp4','gt.json','lines.csv','angles.csv','fire.csv','OT128.pcap']
 with open(o/'SHA256SUMS','w') as f:subprocess.run(['sha256sum']+files,stdout=f,cwd=o,check=True)
 z=dict(id=case,model=meta['model'],stand=meta['stand'],source=meta['source'],bar=target['id'],mount_y_m=round(meta['lidar_to_stand'][1][3],4),drift_m=round(drift,4),frames=900,points=int(s.split()[1]),rays=len(rays),matched=len(rays)-len(bad),rechecked=len(extra))
 print(z,flush=True)
 (o/'verified.tmp').write_text(json.dumps(z));(o/'verified.tmp').rename(o/'verified.json')
certify(os.environ["ID"])
