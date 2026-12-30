"""Stream audit-checked offline IPS chapters. Never materialize media outside tmpfs and MQ."""
import sys,math,io,tarfile,hashlib,base64,gzip,json,itertools
from collections import Counter
from pathlib import Path
import numpy as np
import cv2 as cv
import redis
from 算法.src.接口.输入.ot128 import ScanReader
cv.setNumThreads(1)
D=Path(sys.argv[1]);assert D.parent==Path('/dev/shm/trial29') and D.name in ['%04d'%i for i in range(1,11)]
def load(n):return json.loads((D/n).read_bytes())
def enc(t):return json.dumps(t,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def b64(a):return base64.b64encode(a).decode()
def jpg(a,q=84):
 good,img=cv.imencode('.jpg',a,[cv.IMWRITE_JPEG_QUALITY,q]);assert good;return b64(img)
def rows(n):return [json.loads(x) for x in (D/n).read_bytes().splitlines()]
def sha(b):return hashlib.sha256(b).hexdigest()
case=load('case.json');plan=load('plan.json');cal=load('calibration.json')
ext=cal['extrinsics'];T=np.array(ext['T_S_from_lidar']);Tc=np.array(ext['T_camera_from_lidar'])@np.linalg.inv(T)
assert np.allclose(Tc@ext['T_S_from_camera'],np.eye(4),atol=1e-5)
assert cal['schema']=='vdgs.calibration.v2' and cal['approved']==False and cal['preview_only']
assert case['id']==D.name and case['batch']=='ZHEC_TEST10_20261228'
cam=dict(T=Tc.tolist(),K=cal['camera']['intrinsic_k'],D=cal['camera']['distortion_d'])
lines=[[l['stop_line_id'],l['template_y_m']]for l in cal['stand_line']['stops']]
goal='S'+str(plan['target_stop_id']);target=dict(lines)[goal]
assert abs(dict(lines)['S1'])<1e-5 and len(dict(lines))==len(lines)
stats=Counter();status=Counter();screens=Counter();track=Counter();choice=(-1,0);step=15
scan=ScanReader(D);rays=scan.rays@T[:3,:3].astype('f').T;orig=T[:3,3].astype('f')
def cloud(k):
 dist,refl=scan.ranges(k)
 i=np.flatnonzero((dist>0)&(dist<205))
 v=rays[i]*dist[i,None]+orig
 x,y,z=v.T;keep=(abs(x)<=48)&(y>=-6)&(y<=155)&(z>-.3)&(z<32)
 def even(mask,limit):
  a=np.flatnonzero(mask)
  if len(a)>limit:a=a[np.linspace(0,len(a)-1,limit,dtype=int)]
  return a
 j=np.concatenate((even(keep&(z>.27),17500),even(keep&(z<=.27),850)))
 q=np.empty((len(j),4),'<i2');q[:,:3]=np.rint(v[j]*100);q[:,3]=refl[i[j]]
 return b64(q),len(j)
def box3(air):
 b=air.get('bbox_3d')
 if not b:return None
 x,y,z=b['center_s_m'];l,w,h=b['size_lwh_m']
 a=math.radians(b['yaw_deg']);cs,sn=math.cos(a),math.sin(a)
 return [[round(x+dx*cs-dy*sn,3),round(y+dx*sn+dy*cs,3),round(z+dz,3)]for dx,dy,dz in itertools.product((-l/2,l/2),(-w/2,w/2),(-h/2,h/2))]
def patch(rgb,box):
 if box is None:return None,None
 x,y,r,b=box
 assert 0<=x<r<=4096 and 0<=y<b<=3000,box
 h=min(2250,int(max(170,3*(b-y),3*(r-x))));w=int(h*1.7)
 i=min(max(0,int((x+r-w)/2)),4096-w);j=min(max(0,int((y+b-h)/2)),3000-h)
 return jpg(cv.resize(rgb[j:j+h,i:i+w],(510,300)),89),[i,j,w,h]
def cap():
 c=cv.VideoCapture(str(D/'rgb.mp4'),cv.CAP_FFMPEG,[cv.CAP_PROP_N_THREADS,3])
 assert c.isOpened() and c.get(cv.CAP_PROP_FRAME_COUNT)==scan.count==900
 assert c.get(cv.CAP_PROP_FPS)==10;return c
if '--calcheck' in sys.argv:
 v=cap();assert v.grab()
 print(json.dumps(dict(lines=lines,T=T.tolist(),points=[cloud(i)[1]for i in [0,450,898]],digest=cal['calib_digest'])))
 sys.exit()
ready=load('load.ready.json');p=ready['namespace']
assert p=='vdgs:test:'+case['replay_id']+':scene:ZHEC:'+case['stand']+':'
results=rows('results.jsonl');decisions=rows('decisions.jsonl')
assert len(results)==len(decisions)==1800 and (D/'decision.done.json').is_file()
db=redis.Redis(host='127.0.0.1',port=16379,db=0,decode_responses=True)
records=db.xrange(p+'integration:decisions')
assert len(records)>=len(decisions)
rkey=p+'recognize:test:'+case['replay_id']+':results'
events=db.xrange(rkey)
assert len(events)==len(results)
assert not any(db.exists(p+n)for n in ('config:active','calib:active','validation:current','dynamic:current'))
ids={}
for key,v in records:
 d=json.loads(v['json'])
 ids[sha(enc(d))]=key
for i,(r,d) in enumerate(zip(results,decisions)):
 assert i==r['seq'] and r['schema_version']=='3.0' and r['run_id']==ready['run_id']
 assert json.loads(events[i][1]['payload'])==r
 assert sha(enc(d)) in ids
 assert d['usable']==False and not d['allowed']
 assert d['simulation']['screen']['color']!='GREEN'
 status[r['status']]+=1
capr=cap();assert capr.grab();chap=[];audit={};hist=[]
def put(name,b):
 h=tarfile.TarInfo(name);h.size=len(b);tar.addfile(h,io.BytesIO(b));audit[name]=[sha(b),len(b)]
def frame(k):
 global choice
 i=k*2+1;r,d=results[i],decisions[i];src=r['source'];g=d['simulation'];v=src['video_frame_id'] or None
 assert src['lidar_scan_id']==g['lidar_scan_id']==k+1
 assert (g['video_frame_id']or None)==v
 assert v==(k+2 if k!=899 else None)
 skew=(int(src['scan_end_ns'])-int(src['exposure_ns']))/1e6 if v else None
 assert skew is None or abs(skew)<=35
 air=r.get('aircraft')or {};wheel=r.get('nose_gear')or {}
 plane=air.get('bbox_2d_xyxy_px');gear=wheel.get('bbox_2d_xyxy_px')
 proj=r['preview'].get('nose_gear_projection') or {}
 projected=not gear and bool(proj)
 if projected:
  assert proj['basis']=='RAW_IMAGE_AT_EXPOSURE' and v and abs(proj['dt_ms']+skew)<1e-5
  gear=proj['bbox_2d_xyxy_px']
 typemeta=air.get('type')or {};label=typemeta.get('label')
 if label in ('UNKNOWN','NONE','UNVERIFIED',''):label=None
 if label:track[label]+=1
 corners=box3(air)
 q,pc=cloud(k);assert pc>0
 contact=g['contact_s_m'];dist=g['distance_raw_m'];lat=g['lateral_pilot']
 if contact:
  assert (wheel.get('contact')or {})['state']=='MEASURED'
  assert np.allclose(contact,wheel['contact']['point_s_m'])
  if dist is not None:assert abs(contact[1]-target-dist)<.001
  if lat is not None:assert abs(contact[0]+lat)<.001
 if g['screen']['template']=='GUIDE':
  assert dist is not None and dist>0 and contact
 screens[g['screen']['template']]+=1
 for key,obj in [('plane',plane),('gear',gear),('box3d',corners),('contact',contact),('velocity',g['approach_speed_mps'] is not None),('paired',v),('distance',dist is not None),('type',label)]:
  if obj:stats[key]+=1
 a=b=roi=None
 if v:
  ret,rgb=capr.read();assert ret and rgb.shape==(3000,4096,3)
  a=jpg(cv.resize(rgb,(1024,750),interpolation=cv.INTER_LINEAR))
  b,roi=patch(rgb,gear)
 else:assert not plane and not gear
 rank=40*bool(v)+10*bool(gear)+9*bool(plane)+7*bool(corners)+20*bool(contact)+20*(g['screen']['template']=='GUIDE')+3*bool(label)-min(8,abs(12-dist)/3 if dist is not None else 8)
 if rank>choice[0]:choice=rank,k
 focus=air.get('bbox_3d')or {}
 y=focus.get('center_s_m',[None,None])[1]
 if y is None and contact:y=contact[1]+14
 meta=dict(seq=i,state=r['status'],run=ready['run_id'],decision_entry_id=ids[sha(enc(d))],result_entry_id=events[i][0],source=src,formal_screen=d.get('screen_intent'),approved=False,usable=False,plane_source=air.get('bbox_2d_source'),gear_source='PREVIEW_PROJECTED' if projected else wheel.get('bbox_2d_source'),heading_s=air.get('heading_deg'))
 hist.append([i,v,k+1,g['screen']['template'],dist,pc])
 return dict(scan=k+1,video=v,ms=round((int(src['scan_end_ns'])-int(ready['origin_ns']))/1e6),skew=skew,meta=meta,guide=g,typemeta=typemeta,type=label,track=r.get('track_id'),q=q,jpg=a,patch=b,roi=roi,uv=proj.get("contact_uv_px"),plane=plane,gear=gear,corners=corners,focus=y)
with tarfile.open(mode='w|',fileobj=sys.stdout.buffer,bufsize=1024*1024) as tar:
 for k in range(900):
  chap.append(frame(k))
  if len(chap)==step:
   j=k//step;put(str(j)+'.js',b'ipsPut("'+(D.name+'/'+str(j)).encode()+b'",'+enc(chap)+b');');chap=[]
   if k%150==149:print(D.name,k+1,stats,file=sys.stderr,flush=True)
 for name in ['case.json','plan.json','calibration.json','inputs.sha256','load.ready.json','load.done.json','results.jsonl','infer.done.json','decisions.jsonl','decisions.events.jsonl','decision.done.json']:
  put(name+'.gz',gzip.compress((D/name).read_bytes(),compresslevel=2,mtime=0))
 put('frames.json',enc(hist))
 spec=dict(**case,plan=plan['planned_type'],goal=goal,count=900,step=step,start=choice[1],digest=cal['calib_digest'],lines=lines,bars=[l['template_bar_s_m']for l in cal['stand_line']['stops']],cam=cam,stats=dict(**stats,states=status,screens=screens,types=track))
 put('audit.json',enc(dict(files=audit,group=spec)))
