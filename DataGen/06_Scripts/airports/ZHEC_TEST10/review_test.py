from delivery import *
import math
Q=M/'Reg'/B/'QA'
def evaluate(i):
 plan=get(Q/'locked.json')[i];R=M/'Reg'/B/i;gt=M/'GT'/B/i
 j=get(gt/'gt.json');v=get(R/'verified.json');h=get(R/'QA/checks.json')
 assert j['dataset_split']==v['dataset_split']=='TEST' and j['batch']==B and j['case_id']==i==v['id']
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
def review(i,note):
 guard(M)
 v=evaluate(i)
 assert len(note)>18
 video=get(Q/f'video-{i}.json')
 assert len(video['decode'])==3 and all(r=={'duration_s':90,'frames':900} for r in video['decode'].values())
 hashes=get(Q/f'ingest-{i}.json')
 assert digest(M/'Reg'/B/i/'QA/stages.jpg')==hashes[f'Reg/{B}/{i}/QA/stages.jpg']
 assert (M/'Reg'/B/i/'OT128.pcap').stat().st_size==712800024
 result=dict(**v,reviewed_at=now(),status='accepted',visual_review=note,frames_inspected=[0,150,450,899])
 p=Q/f'review-{i}.json'
 if not p.exists():write(p,result)
 assert get(p)['visual_review']==note
 if i in ('0001','0002'):
  tag=Q/('cargo-approved' if i=='0001' else 'pilot-approved')
  if not tag.exists():write(tag,get(p))
 print(i,v['model'],v['bar'],v['drift_m'],v['beam_confirmations'],v['rechecked'],v['precision_review'])
if __name__=='__main__':review(*sys.argv[1:])
