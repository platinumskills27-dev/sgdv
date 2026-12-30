from pathlib import Path
import hashlib,sys,json,csv,os,subprocess
from collections import Counter
root=Path('08_Exports/Blind10B');labels=root.with_name('Blind10B_GT');qa=Path('07_QA/Blind10B')
remote='remote' in sys.argv
subprocess.run(['sha256sum','-c',qa/'lock.sha256'],check=True)
locked=json.load(open(qa/'locked.json'));stands=json.load(open(root/'stands.json'))
assert len(set(stands.values()))==10 and set(stands)==set(locked)
assert {x.name for x in root.iterdir()}==set(stands)|{'stands.json'}
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  while data:=f.read(2**20):h.update(data)
 return h.hexdigest()
receipt=[];records=[];files={}
for i,item in locked.items():
 case=root/i;gt=labels/i
 assert {p.name for p in case.iterdir()}==({'rgb.mp4','lidar.mp4','OT128.pcap'} if remote else {'rgb.mp4','lidar.mp4'})
 z=json.load(open(gt/'gt.json'));v=json.load(open(gt/'verified.json'))
 assert z['model']==v['model']==item['model'] and z['seed']==item['seed'] and z['stand']==item['stand']==stands[i]
 assert v['rays']==v['matched'] and v['frames']==len(z['frames'])==900
 assert z['frames'][-1]['stand_pose']==[0,0,0]
 assert z['lidar_to_stand'][2][3]==6 and abs(z['lidar_to_stand'][1][3])<=4
 assert len(z['stop_lines'])==6 and sum(l['target'] for l in z['stop_lines'])==1
 for record in (gt/'SHA256SUMS').read_text().splitlines():
  h,name=record.split();p=case/name if name.endswith(('.mp4','.pcap')) else gt/name
  if remote or name!='OT128.pcap':assert digest(p)==h
  files[str(p)]=h
 records.append([i,v['model'],v['stand'],z['seed'],v['mount_y_m'],v['drift_m'],v['points'],v['rays'],v['rechecked']])
 if remote:
  assert (case/'OT128.pcap').stat().st_size==712800024
  assert (qa/i/'case').read_text().split()==[stands[i][1:],'0']
  assert 'intersections Counter()' in (qa/i/'clear.log').read_text()
  assert json.load(open(qa/i/'params.json'))==z
 else:
  assert not list(case.glob('*.pcap'))
  for name in ['rgb','lidar']:
   r=json.load(open(qa/i/(name+'.receipt.json')))
   assert r['ok'];dest=f"Blind10B_{i}_{z['model']}_{z['stand']}_{name}.mp4"
   assert digest(qa/i/dest)==digest(case/(name+'.mp4'))
   receipt.append([i,name,r['data']['message_id'],r['data']['create_time']])
assert len({r[1] for r in records})==10
if not remote:
 assert len({r[2] for r in receipt})==20
 with open(qa/'receipts.csv','w') as f:
  w=csv.writer(f);w.writerow(['id','channel','message_id','create_time']);w.writerows(receipt)
with open(labels/'inventory.csv','w',encoding='utf-8-sig') as f:
 w=csv.writer(f);w.writerow(['id','model','stand','seed','mount_y_m','drift_m','points','sampled_rays','alpha_rechecked']);w.writerows(records)
print('cases',len(records),'rays',sum(r[7] for r in records),'rechecked',sum(r[8] for r in records),'points',sum(r[6] for r in records),'max_drift',max(r[5] for r in records),'receipts',len(receipt))
print('inventory',digest(labels/'inventory.csv'))
