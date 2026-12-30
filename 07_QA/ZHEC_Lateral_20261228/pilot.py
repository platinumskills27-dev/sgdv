from batch import *
import math
Q=M/'Reg'/B/'QA'
def evaluate(i):
 plan=get(Q/'locked.json')[i];R=M/'Reg'/B/i;gt=M/'GT'/B/i
 j=get(gt/'gt.json');v=get(R/'verified.json');h=get(R/'QA/checks.json')
 assert v['id']==i and 'dataset_split' not in j and 'dataset_split' not in v
 assert j['seed']==plan['seed'] and j['model']==plan['model'] and j['stand']==plan['stand']
 cfg=M/'CONFIG'/B/i/'config.json'
 assert encode_config(j,v,(gt/'lines.csv').read_bytes())==cfg.read_bytes()
 assert get(cfg)['stop_line_count']==len(j['stop_lines'])
 assert h['packets']==810000 and h['returns']==v['points'] and h['video_frame_checks']==[0,150,450,899]
 assert h['first_pass']+h['alpha_review']==v['rays']==v['matched']
 assert h['first_pass_abs_m_p50_p95_max'][-1]<.15
 signs=list(csv.DictReader((R/'QA/rays.csv').open()))
 assert len(signs)==v['rays'] and {int(r['frame']) for r in signs}=={0,150,450,899}
 counts={p:sum(r['blender']==r['expected'] and r['expected'].startswith(p) and abs(float(r['error_m']))<.15 for r in signs) for p in ['VDGS_Mast_',v['source'],'Ramp','mast.']}
 assert all(counts.values()),counts
 secondary=get(R/'QA/secondary.json');extra=get(R/'QA/precision.json')
 assert len(secondary)==v['rechecked']
 unresolved=[u for u,name,_,z,hist in secondary if not hist or hist[-1][0]!=name or abs(hist[-1][-1]-float(z))>=.15]
 assert unresolved==[r[0] for r in extra]
 assert all(hist and abs(hist[-1][1]-float(z))<.15 for _,_,z,hist in extra)
 cl=(R/'QA/clear.log').read_text()
 assert 'intersections Counter()' in cl and 'paint ' in cl
 mast=j['mast'];ht=mast['mount_stand_m'][2]
 assert 4.76<=ht<=5.56 and len(mast['ground_hits'])==5 and mast['support_hit'][0]=='VDGS_Mast_arm'
 assert abs(mast['lateral_m'])<=3 and mast['lateral_m']==mast['foot_stand_m'][1]==j['lidar_to_stand'][1][3]
 truth=j['frames'];assert len(truth)==900
 inv=get(A/'mounts.json')[v['stand']]['T_lidar_from_stand']
 for k,t in enumerate(truth):
  assert t['t_s']==k/10 and t['frame']==k
  x,y,a=t['stand_pose']
  assert y==t['lateral_m']
  mapped=[r[0]*x+r[1]*y+r[3] for r in inv[:3]]
  assert math.dist(mapped,t['nosewheel_m'])<1e-6
  dx,dy=[-r[0]*math.cos(a)-r[1]*math.sin(a) for r in inv[:2]]
  assert abs(math.degrees(math.atan2(dy,dx))-t['heading_deg'])<1e-6
 target=plan['layout']['stop_lines'][v['bar']-1]['x_m']
 assert all(t['stand_pose']==[target,0,0] for t in truth[-40:])
 assert v['bar']==plan['target_bar'] and 0<v['drift_m']<=2
 return dict(**v,role=j['role'],seed=j['seed'],height_m=round(ht,5),line_count=len(j['stop_lines']),beam_confirmations=counts,stationary_final_frames=40,packets=h['packets'],pose_frames_checked=len(truth),precision_review=len(extra),first_pass_max_m=h['first_pass_abs_m_p50_p95_max'][-1])

import tempfile
ff=next((V/'02_Tools/tour-env/lib').glob('python*/site-packages/imageio_ffmpeg/binaries/ffmpeg-linux*'))
def check(src,out=None):
 args=[str(ff),'-loglevel','info','-nostdin','-xerror','-threads','3','-i',str(src),'-progress','pipe:1','-an','-vf','showinfo=checksum=0']
 if out:
  args[-1]+=',scale=-2:720:flags=lanczos,setsar=1,pad=1280:720:(ow-iw)/2:0:black'
  args+=['-c:v','libx264','-threads','4','-preset','veryfast','-crf','17','-pix_fmt','yuv420p','-movflags','+faststart',str(out)]
 else:args+=['-f','null','-']
 proc=sp.run(args,capture_output=True,text=True)
 if proc.returncode:raise RuntimeError(proc.stderr[-1024:])
 pts=re.findall(r' n:\s*(\d+)\s+pts:\s*\d+\s+pts_time:([.0-9]+)',proc.stderr)
 assert pts==[(str(k),format(k/10,'g')) for k in range(900)],(len(pts),pts[:2],pts[-2:])
 assert 'Duration: 00:01:30.00' in proc.stderr and '10 fps' in proc.stderr
 assert ('4096x3000' if src.name=='rgb.mp4' else '1280x720') in proc.stderr
 status=dict(line.split('=',1) for line in proc.stdout.splitlines() if '=' in line)
 assert status['progress']=='end' and int(status['frame'])==900 and (out is not None or int(status['out_time_us'])==90000000),status
 return dict(frames=900,duration_s=90)
def inspect(i):
 guard(M)
 assert i in pilos
 manifest=get(Q/f'ingest-{i}.json')
 r=evaluate(i)
 assert (REG/i/'OT128.pcap').stat().st_size==712800024
 dest=Path(ram)/'pilot';dest.mkdir(exist_ok=True,parents=True)
 pic=REG/i/'QA/stages.jpg'
 assert digest(pic)==manifest[str(pic.rel())]
 (dest/(i+'.jpg')).write_bytes(pic.read_bytes())
 with tempfile.TemporaryDirectory(dir='/dev/shm',prefix=B+'-inspect-') as temp:
  video={}
  for name in ('rgb.mp4','lidar.mp4'):
   src=M/'Cal'/B/i/name;tmp=Path(temp)/name
   tmp.write_bytes(src.read_bytes())
   assert digest(tmp)==manifest[str(src.rel())]
   video[name]=check(tmp)
  r['decoded']=video
 r['recorded']=now()
 write(Q/f'pilot-check-{i}.json',r)
 print(i,r['stand'],r['model'],r['bar'],r['matched'],r['drift_m'],r['mount_y_m'],r['height_m'],r['rechecked'],flush=True)
def validate_all():
 for i in pilos:
  if (Q/f'pilot-check-{i}.json').is_file():continue
  start_at=time.monotonic()
  while not (Q/f'ingest-{i}.json').is_file():
   if time.monotonic()-start_at>900:raise TimeoutError(i)
   time.sleep(4)
  inspect(i)
if __name__=='__main__':validate_all()
