from .pilot import OUT,truth,samples,np,json,csv,sys
from 算法.src.识别.接地定位.baseline import fit
from collections import Counter

def run(mode):
    if mode not in ('A','B','C','D'): raise ValueError(mode)
    records=[]
    for rel in samples():
        info,L,poses=truth(rel)
        align=json.loads((OUT/f'mapping-{rel.name}.json').read_text())
        H=None
        if mode=='A': H=np.eye(4)
        elif 'error' not in align: H=np.array(align['T_stand_from_lidar'])@np.linalg.inv(L)
        with np.load(OUT/f'cloud-{rel.name}.npz') as scans:
            rng=np.random.default_rng(103+int(rel.name))
            for k in range(9,899,10):
                x,y,angle=poses[k+1]
                dist=np.linalg.norm(np.array([x,y,0])-L[:3,3])
                row=dict(id=rel.name,model=info['model'],sec=(k+1)//10,dist_m=float(dist),state='mapping_failed',
                         dx_m=None,dy_m=None,cal_x_m=None,cal_y_m=None,points=None)
                records.append(row)
                if H is None: continue
                q=np.vstack([scans[str(j)] for j in (range(k-2,k+1) if mode=='D' else [k])])
                q=q@H[:3,:3].T+H[:3,3]
                row['points']=len(q)
                projected=(H@[x,y,0,1])[:2]
                row['cal_x_m'],row['cal_y_m']=projected-[x,y]
                center=projected.copy()
                if mode in ('C','D'):
                    center+=rng.uniform(-.35,.35,2)
                    angle+=np.deg2rad(rng.uniform(-6,6))
                p,row['state']=fit(q,center,angle)
                if p is not None:
                    row['dx_m'],row['dy_m']=p-[x,y]
    with (OUT/f'{mode}.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=records[0].keys());w.writeheader();w.writerows(records)
    return records

def stats(rows):
    q=np.array([[float(r['dx_m']),float(r['dy_m'])] for r in rows if r['state']=='fit_candidate'])
    n=len(q)
    return dict(total=len(rows),valid=n,both=int((abs(q)<=.05).all(axis=1).sum()) if n else 0,
                cm=np.round(np.percentile(abs(q)*100,[50,95,100],axis=0),2).tolist() if n else None,
                reasons=dict(Counter(r['state'] for r in rows)))

if __name__=='__main__':
    m=sys.argv[1]
    s=stats(run(m))
    print(m,s)
    (OUT/f'stats-{m}.json').write_text(json.dumps(s))
