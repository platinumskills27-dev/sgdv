"""Train-only oracle crop for measuring point support. Ephemeral arrays in tmpfs."""
from .pilot import MQ,OUT,truth,samples,ScanReader,np
from concurrent.futures import ThreadPoolExecutor

def extract(rel):
    m,L,poses=truth(rel)
    r=ScanReader(MQ/'Reg'/rel)
    # Rotate rays to S once. Restrict to a generous gate, then de-skew moving points.
    rays=r.rays@L[:3,:3].T
    xyz=L[:3,3]
    dst=OUT/('cloud-'+rel.name+'.npz')
    arrays={}
    for k in range(9,899,10):
        for i in (k-2,k-1,k):
            dist,_=r.ranges(i)
            center=poses[i,:2]-xyz[:2]
            ids=np.flatnonzero(abs(dist-np.hypot(*center))<4.5)
            q=rays[ids]*dist[ids,None]+xyz
            keep=(np.linalg.norm(q[:,:2]-poses[i,:2],axis=1)<3)&(q[:,2]<1.5)&(q[:,2]>-.15)
            d=poses[i+1]-poses[i]
            d[2]=np.arctan2(np.sin(d[2]),np.cos(d[2]))
            pose=poses[i]+r.dt[ids[keep],None]*10*d
            q=q[keep]
            moving=q[:,2]>.09
            v=q[moving,:2]-pose[moving,:2]
            angle=poses[k+1,2]-pose[moving,2]
            c,s=np.cos(angle),np.sin(angle)
            q[moving,:2]=poses[k+1,:2]+np.c_[c*v[:,0]-s*v[:,1],s*v[:,0]+c*v[:,1]]
            arrays[str(i)]=q.astype('f')
    np.savez(dst,**arrays)
    print(rel.name,len(arrays),sum(map(len,arrays.values())),flush=True)
if __name__=='__main__':
    with ThreadPoolExecutor(3) as pool: list(pool.map(extract,samples()))
