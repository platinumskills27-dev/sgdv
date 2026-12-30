exec(open('06_Scripts/fleet50/base.py').read().split("exec(open(")[0])
from collections import Counter
print('buildings',[(o.name,tuple(round(v) for v in o.dimensions)) for o in s.objects if o.type=='MESH' and o.dimensions.z>7 and ('cargo' in o.name.lower() or o.name.startswith(('T1','T2','T3','WH','HU')))])
for k,o in stands.items():
 if k[0] not in '789' and not o.name.split('_')[1].endswith('F'):continue
 W=np.array(o.matrix_world)
 print(k,o.name.split('_')[1],o['bar'],o['actual_label'],tuple(round(x,1) for x in o.dimensions),tuple(round(x,2) for x in W[:2,0]),[ray(xyz(W,[-16,y,6]),xyz(W,[-185,y,6])) for y in [-3,0,3]])
 if k in ['811','702','813']:print('attrs',dict(o.items()),[m.name for m in o.data.materials])
