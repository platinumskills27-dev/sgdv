import json,hashlib,math,os,csv,collections
from pathlib import Path
import numpy as np,cv2
from stand_paths import STAND_DIR, WORKSPACE

D=Path(os.environ['W'])
dest=Path(os.environ.get('R') or STAND_DIR.parents[1])/'Reg/StandLibrary'
assert dest.parents[1].name=='ZHEC'
dest.mkdir(parents=True,exist_ok=True)
objs,meshes=json.loads((D/'mesh.json').read_text())
def xyz(lat,lon):
 lat,lon=np.radians([lat,lon]);N=6378137/math.sqrt(1-0.00669437999014*math.sin(lat)**2)
 return np.array([N*np.cos(lat)*np.cos(lon),N*np.cos(lat)*np.sin(lon),N*(1-0.00669437999014)*np.sin(lat)])
lat,lon=30.343129447,115.02961121
b,l=np.radians([lat,lon])
R=np.array([[-np.sin(l),np.cos(l),0],[-np.sin(b)*np.cos(l),-np.sin(b)*np.sin(l),np.cos(b)]])
def en(a,b):return R@(xyz(float(a),float(b))-xyz(lat,lon))
apt=(D/'apt.dat').read_text(encoding='utf8',errors='replace').splitlines()
labels="""A350-900 B787-9 B747-400 B777-200|A340-300 A330-200/300 B787-9|A300 A310 A319 A320 A321 B737 B757 B767
A300 A310 B757 A321 A320|A319 B737
B763 MD90|B783|A300 B752 B762|A321 B739|B738|A310|A320 B737 B733|A319
MD90|B763|A300 B752 B762|A321 B739|A310|A319 A320 B733 B737 B738
B767-300|A300 A310 A321 B757-200 B767-200|A319 A320 B737-700/800/900
B773|B777-200 B767-300/300ER|A330-300 A340-300 B767-200/200ER B757-200 A321-100 B737-800/800W/900/900W|A340-200 A330-200 B787-300/800|A300-600R|A310 A319 A320 B737-300/300W/700/700W
B773|A350-900 A343|A333 B763 B772|A342|B783 B788|A300 A332 B752 B762|A321 B739|B738|A310|A320 B737 B733|A319
B773|A330-300 A340-300 B777-200 B767-300/300ER B757-200 A321-100 B737-800/800W/900/900W B787-300/800 A350-900|A340-200 A330-200 B767-200/200ER|A300-600R|A310 A319 A320 B737-300/300W/700/700W
A340-300 A330-200/300|A300 A310 B767 A320 A321 B757|A319 B737
A330-300 A340-300 B747-300|A330-200 B787-9|A300 B757|A310 A319 A320 A321 B767-200/300 B737-800/900
A350-900 A340-600|A340-300/500 B787-9 B747-400 B777-300/300ER|A330-300 B777-200/200LR B767-300/300ER B757-200 A321-100 B737-800/800W/900/900W|A330-200 A340-200 B767-200/200ER|A300-600R|A310 A319 A320 B737-300/300W/700/700W
A350-900 B747-400 B787-9 B767-300/300ER|A330-300 A340-200/300/500 B777-200/200ER B767-200/200ER B757-200 A321-100 B737-800/800W/900/900W B787-3/8|A330-200|A300-600R|A310 A319 A320 B737-300/300W/700/700W
B777-300/300ER|B777-200 B787-9|A340-300 A330-300|A330-200 B787-8|A300 A310 A319 A320 A321 B757-200 B767-200/300 B737-800/900
A340-300/400/500/600 A330-200/300 B777-200/300 B747-400|A300 A310 B757-200/300 B767-200/300|A318 A319 A320 A321 B737-300/700/800/900
MD90|A321 B739|B738|A320 B733 B737 B734 B735|A319
MD90|A321 B739|B738|A320 B733 B737|A319
A321 B739 B738|A320 B733 B737|A319
A321 B739 B738|A320 B733 B737|A319
A321 B739 MD90|B738|A320 B733 B737|A319
MD90|A321 B739|B738|A320 B733 B737 B734 B735 CRJ DORNIER ERJ EMB|A319""".splitlines()
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def chunks(ids):return np.split(ids,np.where(np.diff(ids)>1)[0]+1)
layouts={};lookup={};stands={};records={};used=set();errors=[];faces=np.cumsum([0]+[len(meshes[o[1]][2]) for o in objs])
for i,(name,(fn,vs,tri)) in enumerate(meshes.items()):
 lo=np.min(vs,axis=0)
 image=cv2.imread(str(D/f'sign{i}.png'),0)>127
 rows=chunks(np.where(image[:,40:120].mean(1)>.75)[0])
 center=np.where(image.mean(0)>.8)[0];yc=float(center.mean())
 assert len(center)>0 and len(rows)==len(labels[i].split('|'))
 lines=[]
 for j,(r,label) in enumerate(zip(rows,labels[i].split('|'))):
  x=float(r.mean());ids=np.where(image[round(x)])[0]
  bars=[b for b in chunks(ids) if len(b)>30 and b[0]<yc+60]
  low,high=bars[0][0],bars[-1][-1]
  assert low<yc-80 and high>yc+80 and high<yc+215,(i,j,yc,low,high)
  lines.append(dict(id=j+1,aircraft=label,x_m=round(float((x-rows[0].mean())/250),5),y_range_m=[round(float((z-yc)/250),5) for z in (low-.5,high+.5)]))
 layout=dict(centerline_start_m=[0,0],centerline_direction=[1,0],stop_lines=lines)
 lid='layout_'+hashlib.sha256(json.dumps(layout,sort_keys=True).encode()).hexdigest()[:10]
 layouts[lid]=layout;lookup[name]=(lid,lo[:2]+[rows[0].mean()/250,yc/250],i)
for line in apt:
 if not line.startswith('1300 '):continue
 _,p,q,h,role,types,gate=line.split();point=en(p,q)
 e,k=min((np.linalg.norm(point-o[2:4]),k) for k,o in enumerate(objs))
 name,key,x,y,z,theta=objs[k]
 diff=abs(math.remainder(math.degrees(theta)+float(h)+90,360))
 if e>1 or diff>.1:print('check',gate,e,diff,name)
 assert k not in used,(gate,k,e)
 used.add(k);errors.append(e)
 lid,delta,i=lookup[key];co,si=math.cos(theta),math.sin(theta);rot=np.array([[co,-si],[si,co]])
 xy=np.array([x,y])+rot@delta
 stands[gate]=dict(layout_id=lid,evidence='trace',face=int(faces[k]))
 records[gate]=dict(object=name,mesh=key,texture=meshes[key][0],xy=xy.tolist(),theta=theta,apt_delta_m=round(e,5),angle_delta_deg=round(diff,5),template=i,role=role)
assert len(used)==len(objs)==len(stands)==151
source=dict(scene='ZHEC.blend',mesh='parkingsign/C,D,E · joined triangle index',atlas_sha256={n:digest(D/n) for n in sorted(set(m[0] for m in meshes.values()))},position_basis='ZHEC XP12 OBJ8 mesh + projected UV alpha, local metres from first stop line',max_station_delta_m=round(max(errors),6),aircraft_label_count=sum(len(l['aircraft'].split()) for s in stands.values() for l in layouts[s['layout_id']]['stop_lines']),aircraft_cross_checks=0)
plac=json.loads((Path(os.environ['Z'])/'reference/placements.json').read_text())
for a in plac:
 assert records[a['stand']]['mesh']==a['stop_reference']
 source['aircraft_cross_checks']+=1
db=dict(version=2,unit='m',source=source,layouts=layouts,stands=stands)
print('counts',len(layouts),len(stands),sum(len(layouts[s['layout_id']]['stop_lines']) for s in stands.values()),max(errors));print(records['105'],layouts[stands['105']['layout_id']])
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
save(dest/'stand_library.json',db);save(Path(os.environ.get('V') or WORKSPACE)/'05_Models/ZHEC/placements.json',records)
with open(dest/'audit.csv','w',encoding='utf-8-sig') as f:
 w=csv.writer(f);w.writerow(['stand','layout_id','stop_count','face','object','atlas','apt_delta_m','yaw_delta_deg'])
 for g,s in stands.items():
  rec=records[g];w.writerow([g,s['layout_id'],len(layouts[s['layout_id']]['stop_lines']),s['face'],rec['object'],rec['texture'],rec['apt_delta_m'],rec['angle_delta_deg']])
# XP12 final turn, convert Bezier controls to local stand axes
idx=apt.index('120 Gate 1 Line 3');rec=records['105'];c,t=np.cos(rec['theta']),np.sin(rec['theta'])
nodes=[]
for row in apt[idx+1:idx+8]:
 v=row.split();nodes.append([([ [c,t],[-t,c] ]@(en(*v[j:j+2])-rec['xy'])).tolist() for j in ([1,3] if v[0]=='112' else [1])])
print(nodes);save(Path(os.environ.get('V') or WORKSPACE)/'05_Models/ZHEC/turn105.json',nodes)
