"""Train YOLO26 using only train-list tensors. No framework fallback to val, test, download, or other runs."""
from copy import deepcopy
import sys,time,random
import cv2
import numpy as np
import torch
from ultralytics.nn.tasks import ClassificationModel,DetectionModel
from ultralytics.cfg import get_cfg
from trainer import BASE,HASH,RUN,W,items,classes,progress,write,check

cv2.setNumThreads(1)
torch.set_num_threads(2)
epochs=8

def make(kind):
    detect=kind=='detect'
    side=448 if detect else 224
    yaml='yolo26n.yaml' if detect else 'yolo26n-cls.yaml'
    model=(DetectionModel if detect else ClassificationModel)(yaml,nc=1 if detect else len(classes),verbose=False)
    model.names=dict(enumerate(['aircraft'] if detect else classes))
    model.args=get_cfg(overrides=dict(task=kind,imgsz=side,epochs=epochs,pretrained=False,val=False,plots=False,model=yaml))
    model.task=kind
    return model

def records(kind,sample=False):
    out=[]
    for a in items[:1] if sample else items:
        ident=a['id']
        p=W/'vision'/(ident+'.npz')
        end=time.monotonic()+3600
        while not p.exists():
            if time.monotonic()>end:raise TimeoutError(ident)
            time.sleep(5)
        with np.load(p,allow_pickle=False) as d:
            label=int(d['label'])
            check(str(d['manifest'])==HASH and str(d['case'])==ident and classes[label]==a['model'],'wrong training sample')
            keys=[key[1:] for key in d.files if key.startswith('y') and key[1:].isdigit()]
            check(len(keys)>=3,ident)
            for k in keys:
                bbox=d['y'+k]
                check(np.isfinite(bbox).all() and np.all((bbox>0)&(bbox<=1)),ident)
                out.append((d[('d' if kind=='detect' else 'c')+k],bbox if kind=='detect' else label))
    return out

def loss(model,rows,rng,device):
    detect=model.task=='detect'
    frames=[];gt=[]
    for jpeg,label in rows:
        im=cv2.imdecode(jpeg,cv2.IMREAD_COLOR)
        check(im is not None and im.shape[:2]==(model.args.imgsz,)*2,'invalid image')
        if rng.random()<.25:
            im=cv2.flip(im,1)
            if detect:
                label=label.copy();label[0]=1-label[0]
        frames.append(im[:,:,::-1])
        gt.append(label)
    x=torch.from_numpy(np.stack(frames)).to(device).permute(0,3,1,2).float()/255
    if detect:
        batch=dict(img=x,batch_idx=torch.arange(len(gt),device=device),cls=torch.zeros(len(gt),1,device=device),
                   bboxes=torch.from_numpy(np.array(gt)).float().to(device))
        return model.loss(batch)[0].sum()/len(gt)
    y=torch.tensor(gt,dtype=torch.long,device=device)
    return torch.nn.functional.cross_entropy(model(x),y)

def exp(kind):
    return BASE/'YOLO'/('飞机检测' if kind=='detect' else '机型分类')/'runs'/(RUN+'-'+kind)

def train(kind):
    dest=exp(kind)
    dest.mkdir(exist_ok=True,parents=True)
    detect=kind=='detect'
    torch.manual_seed(306)
    torch.cuda.set_per_process_memory_fraction(.39)
    model=make(kind)
    if not detect:
        body=torch.load(exp('detect')/'last.pt',weights_only=True,map_location='cpu')
        check(body['manifest']==HASH and body['epoch']==epochs,'detector checkpoint')
        state=model.state_dict()
        matched={k:v for k,v in body['net'].items() if k in state and state[k].shape==v.shape and int(k.split('.')[1])<10}
        check(len(matched)>50,'no transferable layers')
        model.load_state_dict(matched,strict=False)
        print('transfer',len(matched),flush=True)
    model.cuda().train()
    rows=records(kind)
    batch,acc=(6,4) if detect else (16,3)
    N=len(rows)
    write(dest/'config.json',dict(manifest=HASH,ids=[x['id'] for x in items],images=N,names=model.names,
          task=kind,epochs=epochs,source='scratch' if detect else RUN+'-detect',val=False,batch=batch,accumulate=acc,lr=.001))
    opt=torch.optim.AdamW(model.parameters(),lr=.001)
    scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(opt,epochs,eta_min=.00008)
    start=steps=0
    if (dest/'last.pt').exists():
        ck=torch.load(dest/'last.pt',map_location='cpu',weights_only=True)
        check(ck['manifest']==HASH and ck['task']==kind,'resume mismatch')
        model.load_state_dict(ck['net']);opt.load_state_dict(ck['opt']);scheduler.load_state_dict(ck['scheduler'])
        start,steps=ck['epoch'],ck['steps']
        if detect:
            model.criterion=model.init_criterion()
            for _ in range(start):model.criterion.update()
    progress(kind,start,epochs,f'白名单 1080 组，实际 {N} 张训练图，计划 {epochs} 轮。')
    for epoch in range(start,epochs):
        torch.manual_seed(306+epoch)
        rng=random.Random(306+epoch)
        idx=list(range(N));rng.shuffle(idx)
        cum=0.;n=0
        for j in range(0,N,batch*acc):
            group=idx[j:j+batch*acc]
            opt.zero_grad(set_to_none=True)
            for z in range(0,len(group),batch):
                part=group[z:z+batch]
                val=loss(model,[rows[i] for i in part],rng,'cuda')
                check(torch.isfinite(val).item(),'nonfinite loss')
                (val*(len(part)/len(group))).backward()
                cum+=len(part)*val.item();n+=len(part)
            torch.nn.utils.clip_grad_norm_(model.parameters(),10.,error_if_nonfinite=True)
            opt.step();steps+=1
            if steps==1 or steps%40==0:
                print(kind,epoch+1,n,steps,cum/n,flush=True)
                progress(kind,epoch+n/N-1e-6,epochs,f'第 {epoch+1} 轮，已处理 {n}/{N} 张，训练均值损失 {cum/n:.4f}。')
        scheduler.step()
        if detect:model.criterion.update()
        write(dest/'last.pt',dict(manifest=HASH,task=kind,epoch=epoch+1,steps=steps,net=model.state_dict(),
            opt=opt.state_dict(),scheduler=scheduler.state_dict()))
        write(dest/f'epoch-{epoch+1:02d}.json',dict(n=n,steps=steps,loss=cum/n))
    model.criterion=None
    write(dest/'final.pt',dict(model=deepcopy(model).cpu().eval(),train_args=vars(model.args),epoch=epochs-1,manifest=HASH))
    progress(kind,epochs,epochs,f'已完成 {epochs} 轮，权重仅归档，未用测试集评估或上线。')

if __name__=='__main__':
    if sys.argv[1]=='check':
        for kind in ('detect','classify'):
            model=make(kind).train()
            with torch.no_grad():
                val=loss(model,records(kind,True)[:2],random.Random(1),'cpu')
                check(torch.isfinite(val).item(),kind)
                print('forward check',kind,val.item(),flush=True)
    else:
        check(sys.argv[1] in ('detect','classify'),'task')
        train(sys.argv[1])
