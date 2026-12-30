import json,hashlib,math,os,csv,collections
from pathlib import Path
import numpy as np,cv2
MODELS=Path.cwd()/"05_Models/ZHEC"
D=Path(__file__).resolve().parent
def xyz(lat,lon):
 lat,lon=np.radians([lat,lon]);N=6378137/math.sqrt(1-0.00669437999014*math.sin(lat)**2)
 return np.array([N*np.cos(lat)*np.cos(lon),N*np.cos(lat)*np.sin(lon),N*(1-0.00669437999014)*np.sin(lat)])
lat,lon=30.343129447,115.02961121
b,l=np.radians([lat,lon])
R=np.array([[-np.sin(l),np.cos(l),0],[-np.sin(b)*np.cos(l),-np.sin(b)*np.sin(l),np.cos(b)]])
def en(a,b):return R@(xyz(float(a),float(b))-xyz(lat,lon))
apt=(D/'apt.dat').read_text(encoding='utf8',errors='replace').splitlines()
r=json.load(open(MODELS/'placements.json'))['346']
c,s=math.cos(r['theta']),math.sin(r['theta']);rot=np.array([[c,s],[-s,c]])
def coords(w):return rot@(en(*w)-r['xy'])
paths={};points=[];label=""
for line in apt:
 if line.startswith('120 '): label=line[4:];points=[]
 elif line[:4] in ('111 ','112 ','113 ','114 ','115 ','116 '):
  a=line.split()
  points.append([coords(a[j:j+2]) for j in ([1,3] if a[0] in ('112','114','116') else [1])])
  if a[0] in ('113','114','115','116'):
   paths[label]=points;points=[]
placements=json.loads((MODELS/'placements.json').read_text())
def routes(gate):
 p=placements[gate];c,s=math.cos(p['theta']),math.sin(p['theta']);t=np.array([[c,s],[-s,c]])
 res=[]
 for label,curve in paths.items():
  if not label.startswith("Ramp 3 Line "):continue
  if len(curve) not in (6,7):continue
  reverse=len(curve)==7
  nodes=[[t@(rot.T@point+r['xy']-p['xy']) for point in seg] for seg in curve]
  if reverse:nodes=nodes[:0:-1]
  if not(60<nodes[5][0][0]<150 and abs(nodes[5][0][1])<.4):continue
  if [len(x) for x in nodes]!=[2,2,2,1,2,1]:continue
  if reverse:
   for k in (0,1,2,4):nodes[k][1]=2*nodes[k][0]-nodes[k][1]
  res.append((int(label.split()[-1]),[[v.tolist() for v in seg] for seg in nodes]))
 return res
