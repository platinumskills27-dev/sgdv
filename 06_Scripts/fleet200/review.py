"""Audit assignments, actual layouts, supports, and all departures from the centerline."""
import batch as b
from nas import share,get,Q,B
from pathlib import Path
import math,json,subprocess,csv,io,sys
def check(i,spec,z):
 assert z['role']==spec['role'] and z['model']==spec['model'] and z['seed']==spec['seed'] and z['stand']==spec['stand']
 layout=spec['layout']['stop_lines']
 assert len(z['stop_lines'])==len(layout)==6 and all(item['labels']==l['aircraft'] for item,l in zip(z['stop_lines'],layout))
 target,=[l for l in z['stop_lines'] if l['target']]
 mount=z['lidar_to_stand']
 drift=max(abs(r['lateral_m']) for r in z['frames'] if r['stand_pose'][0]<=z.get('straight_entry_m',95))
 assert mount[2][3]==6 and 0<drift<=2 and abs(mount[1][3])<=4
 assert len(z['frames'])==900 and all(r['stand_pose']==[0,0,0] for r in z['frames'][-40:])
 if spec['role']=='cargo':
  assert 161<=int(i)<=300
  assert spec['apron'] in (7,9) and z['support']=='mast'
  assert len(z['mast']['ground_hits'])==5 and all(o in ['GE01','GE02','GE08','GE09','GE10'] and abs(7-d)<.06 for o,d in z['mast']['ground_hits'])
  assert z['mast']['marking_face']==spec['face']
  assert target['id']==spec['target_bar'] and {'MD-11F':'MD11','A350F':'A350-900','B757-200F':'B757'}[spec['model']] in target['labels'].split()
  assert z['schedule']['initially_free'] or z['stand']==z['base_gate']
 else:assert 101<=int(i)<=160 and z['support']=='terminal_wall'
 return [i,spec['role'],z['model'],z['stand'],spec.get('face',''),target['id'],target['labels'],z['support'],mount[2][3],round(mount[1][3],6),round(drift,6),z['seed']]
def run(n):
 with share() as s:
  plan=json.loads(get(s,Q/'locked.json'))
  shared=json.loads(get(s,Q/'progress.json'))['ids']
  interim=[i for i in plan if int(i)<=100+n and i not in shared]
  cmds=f'cd /dev/shm/{B}; python3 -c '+b.sp.list2cmdline(['import pathlib as p,json;print(json.dumps({i:json.loads((p.Path(i)/"params.json").read_text()) for i in '+str(interim)+' if (p.Path(i)/"ready").exists() and "intersections Counter()" in (p.Path(i)/"clear.log").read_text()}))'])
  temp=json.loads(subprocess.check_output(['wellocean',cmds])) if interim else {}
  results=[];missing=[]
  for i,spec in list(plan.items())[:n]:
   if i in shared:
    assert b'intersections Counter()' in get(s,Path('Reg')/B/i/'QA/clear.log')
    z=json.loads(get(s,Path('GT')/B/i/'gt.json'))
   elif i in temp:z=temp[i]
   else:missing.append(i);continue
   results.append(check(i,spec,z))
  print('reviewed',len(results),'missing',missing,'mount',max(abs(r[-3]) for r in results),'drift',max(r[-2] for r in results))
  assert len(set(row[-1] for row in results))==len(results)
  if len(results)==n:
   b.write(b.Q/f'preflight-{n}.csv',b.csvdata([['id','role','model','stand','GE05_face','target_line','label','support','height_m','offset_m','drift_m','seed']]+results))
if __name__=='__main__':run(int(sys.argv[1]))
