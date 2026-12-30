exec(open("06_Scripts/pilot/base.py").read())
from collections import Counter
print('TYPES',Counter(o.type for o in s.objects),[o.name for o in s.objects if not o.library and not 'stand' in o and o.type=='MESH'][:20])
for gate in ['518','403','408']:
 a=stands[gate];W=np.array(a.matrix_world)
 print(gate,[(k,list(np.round(xyz(np.linalg.inv(W),o.location),1))) for k,o in stands.items() if (o.location-a.location).length<240])
 for dy in [-3.9,-3,-2,-1,0,1,2,3,3.9]:
  get=lambda x,y,z:xyz(W,[x,y,z])
  obj,d=ray(get(-16,dy,6),get(-85,dy,6))
  if not obj.startswith('T3'):print(dy,obj);continue
  p=get(-15.5-d,dy,6)
  print(dy,d,[ray(p,get(x,y,z))[0] for x,y,z in [(0,0,0),(0,0,4),(120,0,6),(130,30,8),(130,-30,8)]])
