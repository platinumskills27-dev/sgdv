"""Validation-only crops. Reference labels stored separately from inference inputs."""
from 算法.Model.gearstream import cases,send,temporary,ScanReader,windows,crop,Path,np,io,json
def val(pair):
    key,role=pair
    assert role=='validation'
    folder=Path('/dev/shm/avfusion-labels')/role/key
    g=dict(np.load(folder/'labels.npz'))
    L=g['T_stand_from_lidar'].astype('f')
    frames=list(range(19,899,120))
    clouds={};ref={}
    with temporary(key,scans=frames) as src:
        r=ScanReader(src)
        for k in frames:
            xyz,refl,t,_=r.scan(k)
            p=windows[role+'/'+key+'/'+str(k)]
            q=xyz@L[:3,:3].T+L[:3,3]
            points,center,R=crop(q,refl,t-.1*k,p)
            clouds[str(k)]=points
            ref[str(k)]=dict(xy=g['nominal_contact'][k+1,:2].tolist(),center=center.tolist(),R=R.tolist(),valid=bool(g['axle_valid']))
    (folder/'val-reference.json').write_text(json.dumps(ref))
    buf=io.BytesIO()
    np.savez_compressed(buf,**clouds)
    return key+'/points.npz',buf.getvalue()
if __name__=='__main__':send([p for p in cases() if p[1]=='validation'],val)
