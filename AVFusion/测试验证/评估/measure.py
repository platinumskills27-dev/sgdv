import json,torch,numpy as np
from pathlib import Path
from 算法.src.识别.Centerpoint.gear import Gear,decode
from 算法.src.识别.预处理.local import bins
from 算法.src.识别.接地定位.ground import measure

def run():
    base=Path('/dev/shm/avfusion-p6')
    files=sorted(base.rglob('points.npz'))
    assert len(files)==121
    model=Gear().cuda().eval()
    model.load_state_dict(torch.load('算法/Model/Centerpoint/鼻轮/runs/gear-001/best.pt',weights_only=True)['net'])
    results={}
    with torch.inference_mode():
        for f in files:
            key=str(f.parent.relative_to(base))
            with np.load(f) as d:
                clouds=dict(d)
            x=torch.zeros(len(clouds),9*384*384,device='cuda')
            for i,p in enumerate(clouds.values()):
                x[i,bins(p)]=1
            pred=[t.cpu().numpy() for t in decode(model(x.reshape(-1,9,384,384)))]
            results[key]={k:measure(p,*(v[i] for v in pred)) for i,(k,p) in enumerate(clouds.items())}
    print(json.dumps(results,allow_nan=False))
if __name__=='__main__':run()
