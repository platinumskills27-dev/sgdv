"""Host-side train-only feature builder. All data paths derive from signed-off IDs."""
import ctypes as ct,json,os,sys,tempfile,hashlib,io,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from freeze import W,batch,sha,require
from 算法.src.接口.输入.ot128 import ScanReader
from 算法.src.识别.预处理.bev import voxelize
sys.path.insert(0,str(Path(os.environ['ROOT']).parent/'DataGen/06_Scripts/airports/ZHEC_Lateral'))
from share import Share,path

MANIFEST='f2195b9873c80fdd51e887faca5140577efba5be857737edb7752d58a0ea28f9'
blob=(W/'manifest.json').read_bytes()
require(sha(blob)==MANIFEST,'train allowlist changed')
spec=json.loads(blob)
cases=spec['train']
geo=json.loads((W/'geometry.json').read_bytes())
scans=range(19,899,60)

def source(s,pos):
    a=cases[pos]
    i=a['id']
    require(int(i)>10 and a['stand']!='346','isolation')
    def read(area,file):
        v=b''.join(s.read(f'{area}/{batch}/{i}/{file}'))
        require(sha(v)==a['hashes'][file],(i,file))
        return v
    g=json.loads(read('GT','gt.json'))
    c=json.loads(read('Reg','camera.json'))
    require(g['model']==a['model'] and str(g['stand'])==a['stand'] and g['seed']==a['seed'] and g['airport']=='ZHEC',i)
    m=geo[g['model']]
    require(m['donor']==g['aircraft_asset'] and len(g['frames'])==900 and g['origin'].startswith('O first stop'),i)
    require(c['camera']['image_size']==[4096,3000] and np.allclose(g['K'],c['camera']['K']) and np.allclose(g['lidar_to_camera'],c['T_camera_from_lidar']),i)
    L=np.array(g['lidar_to_stand'])
    require(np.allclose(np.linalg.inv(g['camera_to_stand'])@L,c['T_camera_from_lidar'],atol=2e-6),i)
    pose=np.array([f['stand_pose'] for f in g['frames']])
    wheel=np.array([f['nosewheel_m'] for f in g['frames']])
    require(np.max(abs(wheel@L[:3,:3].T+L[:3,3]-np.c_[pose[:,:2],np.zeros(900)]))<.001,i)
    require(all(k==f['frame'] and abs(k*.1-f['t_s'])<1e-6 for k,f in enumerate(g['frames'])),i)
    return a,i,read,g,c,m,L.astype('f'),pose

def place(pose,local):
    x,y,r=pose
    co,si=np.cos(r),np.sin(r)
    return np.array(local)@np.array([[co,si,0],[-si,co,0],[0,0,1]])+[x,y,0]

def lidar(s,pos):
    a,i,read,g,c,m,L,pose=source(s,pos)
    cl=spec['classes'].index(a['model'])
    out={}
    with tempfile.TemporaryDirectory(dir='/dev/shm') as folder:
        d=Path(folder)
        for name in ('angles.csv','fire.csv'):(d/name).write_bytes(read('Reg',name))
        # Range reads for sampled full rotations. Do not stage the complete 713 MB source.
        h=ct.c_void_p()
        s.call('open',path(f'Reg/{batch}/{i}/OT128.pcap'),os.O_RDONLY,ct.byref(h))
        try:
            with (d/'OT128.pcap').open('wb') as f:
                f.truncate(712800024)
                for start,n in [(0,40)]+[(24+k*792000,792000) for k in scans]:
                    buf=ct.create_string_buffer(n)
                    got=s.call('pread',h,ct.c_uint64(start),ct.c_uint64(n),buf)
                    require(got==n,(i,got))
                    f.seek(start);f.write(buf.raw)
        finally:s.call('close',h)
        reader=ScanReader(d)
        for k in scans:
            xyz,_,_,_=reader.scan(k)
            q=xyz@L[:3,:3].T+L[:3,3]
            pose1=pose[k+1]
            body=place(pose1,m['body']['center'])
            nose=place(pose1,m['nose'])
            yaw=pose1[2]%(2*np.pi)-np.pi
            if not (-8<=body[0]<196.8 and abs(body[1])<96):continue
            out[f'x{k}']=voxelize(q).astype('i')
            out[f'y{k}']=np.r_[body,m['body']['size'],yaw,nose,cl].astype('f')
            out[f'g{k}']=np.r_[place(pose1,m['gear']['center']),m['gear']['size'],place(pose1,m['axle']),not m['geometry_review']].astype('f')
            # Uniform fixed spatial mask only. Gear windows are chosen later by out-of-fold predictions.
            xyz=q[(q[:,2]>.085)&(q[:,2]<1.62)&(q[:,0]>-20)&(q[:,0]<200)&(abs(q[:,1])<96)]
            out[f'p{k}']=xyz.astype('f')
    require(len(out)>=40,(i,len(out)))
    return out

def build(pos):
    mode=sys.argv[1]
    dist=W/mode/(cases[pos]['id']+'.npz')
    if dist.is_file():return
    for trial in range(4):
        try:
            s=Share()
            try:
                if mode=='lidar':out=lidar(s,pos)
                elif mode=='vision':
                    from visual import vision
                    out=vision(s,pos)
                else:raise ValueError(mode)
            finally:s.close()
            with dist.with_suffix('.tmp').open('wb') as f:
                np.savez(f,**out,manifest=MANIFEST,case=cases[pos]['id'])
            dist.with_suffix('.tmp').replace(dist)
            return
        except OSError:
            if trial==3:raise
            time.sleep(2**trial)

if __name__=='__main__':
    mode=sys.argv[1]
    (W/mode).mkdir(exist_ok=True)
    start=time.monotonic()
    with ThreadPoolExecutor(int(os.environ.get('THREADS','4'))) as pool:
        for j,_ in enumerate(pool.map(build,range(int(sys.argv[2]) if len(sys.argv)>2 else len(cases))),1):
            if j==1 or j%20==0: print(mode,j,round(time.monotonic()-start,2),flush=True)
