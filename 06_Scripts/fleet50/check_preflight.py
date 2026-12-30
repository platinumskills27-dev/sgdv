from batch import Q, R, read,write,sp,json,stamp
import math
plan=read(Q/'locked.json')
checks={}
for i,spec in plan.items():
 if i in ['01','02','03']:
  v=read(R/i/'verified.json')
  checks[i]=dict(stand=v['stand'],model=v['model'],seed=spec['seed'],mount=v['mount_y_m'],drift=v['drift_m'],clear=True)
  continue
 root='/dev/shm/Fleet50_20261223/'+i
 out=sp.check_output(['wellocean',f'cd {root} && test -f ready && grep -q "intersections Counter()" clear.log && cat params.json'])
 z=json.loads(out)
 assert len(z['frames'])==900 and all(z[k]==spec[k] for k in ('stand','model','seed'))
 assert z['lidar_to_stand'][2][3]==6
 mount=z['lidar_to_stand'][1][3]
 drift=max(abs(f['lateral_m']) for f in z['frames'] if f['stand_pose'][0]<=95)
 assert 0<drift<=2 and abs(mount)<=4 and all(f['stand_pose']==[0,0,0] for f in z['frames'][-40:])
 checks[i]=dict(stand=z['stand'],model=z['model'],seed=z['seed'],mount=mount,drift=drift,clear=True)
assert len(checks)==len({v['seed'] for v in checks.values()})==50 and len({v['mount'] for v in checks.values()})==50
stats=dict(cases=len(checks),types=len({v['model'] for v in checks.values()}),stands=len({v['stand'] for v in checks.values()}),max_drift=max(v['drift'] for v in checks.values()),max_abs_mount=max(abs(v['mount']) for v in checks.values()))
print(stats)
write(Q/'preflight.json',dict(time=stamp(),summary=stats,records=checks))
