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
def nearest():
 for name,t in paths.items():
  if 'Ramp 3 Line' not in name:continue
  if any(-3<p[0][0]<175 and abs(p[0][1])<24 for p in t):print(name,len(t),np.round([p[0] for p in t],1).tolist()[:14])
if __name__=='__main__':nearest()
