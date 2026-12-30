import torch,numpy as np,os,json,time
from pathlib import Path
from 算法.src.识别.Centerpoint.gear import Gear,decode,loss
from 算法.src.识别.预处理.local import rotation

root=Path('算法/Model/Centerpoint/鼻轮')
out=root/'runs/gear-001'
out.mkdir(exist_ok=True,parents=True)
def save(name,data):
    tmp=out/(name+'.tmp')
    if name.endswith('.pt'):torch.save(data,tmp)
    else:tmp.write_text(json.dumps(data,allow_nan=False,indent=2))
    tmp.replace(out/name)

def load():
    arrays=[];labels=[];roles={}
    for role,n in [('train',186),('validation',121)]:
        roles[role]=[]
        base=root/'features-v1'/role
        files=sorted(base.rglob('samples.npz'))
        if len(files)!=n: raise ValueError(role)
        for f in files:
            folder=Path('算法/Model/派生标签/geo-v1')/role/f.parent.relative_to(base)
            meta=json.loads((folder/'meta.json').read_text())
            if meta['role']!=role or not meta['key'].startswith('ZBAA/'): raise ValueError(meta)
            g=dict(np.load(folder/'labels.npz'))
            with np.load(f) as z:
                for k in sorted(key[1:] for key in z.files if key.startswith('v')):
                    p=z['p'+k];cells=z['v'+k];i=int(k)+1
                    R=rotation(p[3]+np.pi)
                    def local(u):return np.r_[(u[:2]-p[:2])@R-[6.,0.],u[2]]
                    gear=local(g['gear'][i])
                    x,y=((gear[:2]+7.68)*25).astype(int)
                    support=((abs(cells%384-x)<18)&(abs(cells//384%384-y)<18)).sum()
                    visible=np.max(abs(gear[:2]))<7.55 and support>=4
                    roles[role].append(len(labels))
                    arrays.append(cells)
                    labels.append(np.r_[gear,g['gear_size'],local(g['axle'][i]),g['axle_valid'],visible])
    ix=np.full((len(labels),max(map(len,arrays))),9*384*384,'i')
    for i,a in enumerate(arrays):ix[i,:len(a)]=a
    print('loaded',ix.shape,'positive candidates',sum(t[-1] for t in labels),flush=True)
    return roles,torch.from_numpy(ix).cuda(),torch.tensor(np.array(labels),device='cuda',dtype=torch.float32)

def train():
    torch.manual_seed(702)
    groups,ix,t=load()
    def batch(ids):
        x=torch.zeros(len(ids),9*384*384+1,device='cuda')
        x.scatter_(1,ix[ids].long(),1.)
        return x[:,:-1].reshape(-1,9,384,384).contiguous(memory_format=torch.channels_last),t[ids]
    model=Gear().cuda().to(memory_format=torch.channels_last)
    opt=torch.optim.AdamW(model.parameters(),lr=.002)
    scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(opt,10,eta_min=.00015)
    best=1e6;history=[]
    meta=dict(code=os.environ['REV'],architecture='gear-v1',windows='windows-001',split='1b4b9ecd8487',voxel_m=.04,epochs=10)
    if (out/'last.pt').exists():
        s=torch.load(out/'last.pt',map_location='cpu',weights_only=True)
        if s['meta']!=meta: raise ValueError('snapshot mismatch')
        model.load_state_dict(s['net']);opt.load_state_dict(s['opt']);scheduler.load_state_dict(s['scheduler'])
        best=s['best'];history=s['history'];torch.set_rng_state(s['rng'])
    for epoch in range(len(history),10):
        model.train();tic=time.time();ls=[]
        batches=torch.tensor(groups['train'])[torch.randperm(len(groups['train']))].split(12)
        opt.zero_grad(set_to_none=True)
        for j,ids in enumerate(batches):
            x,gt=batch(ids)
            with torch.autocast('cuda',dtype=torch.bfloat16): y=model(x)
            val=loss(y,gt)
            if not torch.isfinite(val): raise ValueError('loss')
            (val/(1 if j==len(batches)-1 and j%2==0 else 2)).backward()
            if j%2 or j==len(batches)-1:
                torch.nn.utils.clip_grad_norm_(model.parameters(),10.)
                opt.step();opt.zero_grad(set_to_none=True)
            ls.append(val.detach())
        scheduler.step();model.eval();diff=[];support=[];conf=[]
        with torch.no_grad():
            for ids in torch.tensor(groups['validation']).split(16):
                x,gt=batch(ids)
                gear,_,axle,score=decode(model(x))
                diff.append(torch.linalg.vector_norm(gear[:,:2]-gt[:,:2],dim=1))
                support.append(gt[:,10].bool());conf.append(score)
        e=torch.cat(diff);valid=torch.cat(support);score=torch.cat(conf)
        d=e[valid]
        objective=d.clamp(max=1).mean().item()
        m=dict(epoch=epoch+1,loss=torch.stack(ls).mean().item(),supported=len(d),total=len(e),
               gear_p50_m=d.median().item(),gear_p95_m=d.quantile(.95).item(),
               recall_30cm=((e<.30)&(score>.1)).float().mean().item(),
               objective=objective,seconds=time.time()-tic,peak_mb=torch.cuda.max_memory_allocated()/1e6)
        print(m,flush=True);history.append(m)
        if objective<best:
            best=objective
            save('best.pt',dict(net=model.state_dict(),meta=meta,metrics=m))
        save('last.pt',dict(net=model.state_dict(),meta=meta,history=history,best=best,rng=torch.get_rng_state(),opt=opt.state_dict(),scheduler=scheduler.state_dict()))
        save('metrics.json',history)
    s=torch.load(out/'best.pt',weights_only=True)
    model.load_state_dict(s['net'])
    with torch.no_grad():assert torch.isfinite(model(batch([0])[0])).all()
    save('verified.json',s['metrics'])
if __name__=='__main__':train()
