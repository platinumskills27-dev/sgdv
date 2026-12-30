import json,hashlib,math,os,csv,collections
from pathlib import Path
import numpy as np,cv2
from stand_paths import MODELS
D=Path(os.environ['W'])
def xyz(lat,lon):
 lat,lon=np.radians([lat,lon]);N=6378137/math.sqrt(1-0.00669437999014*math.sin(lat)**2)
 return np.array([N*np.cos(lat)*np.cos(lon),N*np.cos(lat)*np.sin(lon),N*(1-0.00669437999014)*np.sin(lat)])
lat,lon=30.343129447,115.02961121
b,l=np.radians([lat,lon])
R=np.array([[-np.sin(l),np.cos(l),0],[-np.sin(b)*np.cos(l),-np.sin(b)*np.sin(l),np.cos(b)]])
def en(a,b):return R@(xyz(float(a),float(b))-xyz(lat,lon))
apt=(D/'apt.dat').read_text(encoding='utf8',errors='replace').splitlines()
r=json.load(open(MODELS/'placements.json'))['307']
c,s=math.cos(r['theta']),math.sin(r['theta']);rot=np.array([[c,s],[-s,c]])
def coords(w):return rot@(en(*w)-r['xy'])
idx=apt.index('120 Ramp 3 Line 160')
assert '1301 D cargo' in apt[next(j for j,l in enumerate(apt) if l.startswith('1300 ') and l.endswith(' 307'))+1]
nodes=[]
for row in apt[idx+1:idx+7]:
 z=row.split();nodes.append([coords(z[j:j+2]).tolist() for j in ([1,3] if z[0]=='112' else [1])])
print(nodes)
(MODELS/'turn307.json').write_text(json.dumps(nodes,indent=2))
