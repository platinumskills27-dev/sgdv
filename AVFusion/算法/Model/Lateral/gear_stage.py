"""Two-fold out-of-fold crops for the separate gear model. No true pose selects a window."""
import json
import time

import numpy as np
import torch

from trainer import BASE,HASH,RUN,W,items,fit,check,progress,write,tensor,decode,rotation,bins

@torch.inference_mode()
def generate(model,indices):
    model.eval()
    valid=total=0
    for i in indices:
        ident=items[i]['id']
        out=W/'gear'/(ident+'.npz')
        values={}
        with np.load(W/'lidar'/(ident+'.npz')) as a:
            check(str(a['manifest'])==HASH and str(a['case'])==ident,ident)
            keys=[k[1:] for k in a.files if k.startswith('x')]
            preds=decode(model(tensor([a['x'+k] for k in keys],(480,512))))
            anchors=preds['nose'].cpu().numpy()
            angles=preds['angle'].cpu().numpy()
            for k,nose,yaw in zip(keys,anchors,angles):
                check(np.isfinite(nose).all() and np.isfinite(yaw),'non-finite crop')
                R=rotation(yaw+np.pi)
                center=nose[:2]+6*R[:,0]
                q=a['p'+k]
                q[:,:2]=(q[:,:2]-center)@R
                cells=bins(q[(np.abs(q[:,:2])<7.68).all(1)]).astype('i')
                def local(p):
                    return np.r_[(p[:2]-center)@R,p[2]]
                g=a['g'+k]
                gear=local(g[:3])
                x,y=((gear[:2]+7.68)*25).astype(int)
                support=((abs(cells%384-x)<18)&(abs(cells//384%384-y)<18)).sum()
                visible=np.max(abs(gear[:2]))<7.55 and support>=4
                values['x'+k]=cells
                values['y'+k]=np.r_[gear,g[3:6],local(g[6:9]),g[9],visible].astype('f')
                values['window'+k]=np.r_[nose,yaw]
                total+=1;valid+=int(visible)
        with out.with_suffix('.tmp').open('wb') as f:
            np.savez(f,**values,manifest=HASH,case=ident)
        out.with_suffix('.tmp').replace(out)
    print('OOF windows',len(indices),valid,total,flush=True)
    check(valid>0,'no supported gear labels')
    return dict(supported=valid,total=total)

def stage():
    torch.cuda.set_per_process_memory_fraction(.35)
    torch.set_num_threads(2)
    (W/'gear').mkdir(exist_ok=True)
    indices=list(range(len(items)))
    folds=[indices[::2],indices[1::2]]
    check(not set(folds[0]).intersection(folds[1]),'fold overlap')
    progress('gear',0,24,'鼻轮训练从两折交叉预测开始，按架次分离整机模型训练和搜索窗生成。')
    for fold in range(2):
        model=fit('exclude'+str(fold),folds[1-fold],6,459+fold,'gear',fold*7,24)
        report=generate(model,folds[fold])
        write(W/f'windows-{fold}.json',dict(report,held_out=[items[i]['id'] for i in folds[fold]]))
        progress('gear',(fold+1)*7,24,f'第 {fold+1} 折已生成独立预测窗，有点支持 {report["supported"]}/{report["total"]}。')
        del model
    fit('gear',indices,10,701,'gear',14,24)

if __name__=='__main__':stage()
