"""Initial 12 epoch supervised run. Held-out validation only. No inference reads GT."""
import torch,numpy as np,os,json,time,random
from pathlib import Path
from 算法.src.识别.Centerpoint.net import Center,decode,loss

BASE=Path.cwd()
G=BASE/'算法/Model/派生标签/geo-v1'
ROOT=BASE/'算法/Model/Centerpoint/整机'
features=ROOT/'features-v1'
out=ROOT/'runs'/os.environ.get('TRAIN_ID','full-001')
out.mkdir(exist_ok=True,parents=True)
def write(name,info):
    p=out/name
    t=p.with_suffix('.tmp')
    t.write_text(json.dumps(info,ensure_ascii=False,indent=2,allow_nan=False))
    t.replace(p)
def save(name,record):
    p=out/name
    t=p.with_suffix('.tmp')
    torch.save(record,t);t.replace(p)

def load():
    classes=sorted({json.loads(p.read_text())['model'] for p in (G/'train').rglob('meta.json')})
    all_idx=[];inds=[];targets=[];groups={}
    for role,count in [('train',186),('validation',121)]:
        groups[role]=[]
        paths=sorted((features/role).rglob('samples.npz'))
        if len(paths)!=count: raise RuntimeError((role,len(paths)))
        for p in paths:
            geo=G/p.parent.relative_to(features)
            meta=json.loads((geo/'meta.json').read_bytes())
            if meta['role']!=role or not meta['key'].startswith('ZBAA/') or '/Blind' in meta['key']: raise ValueError(meta)
            a=dict(np.load(geo/'labels.npz'))
            with np.load(p) as v:
                for key in v.files:
                    i=int(key[1:])+1
                    t=np.r_[a['body'][i],a['size'],a['heading'][i],a['nose'][i],classes.index(meta['model'])]
                    if not -8<=t[0]<196.8 or not -96<=t[1]<96: raise ValueError(t)
                    groups[role].append(len(targets));targets.append(t)
                    ix=v[key];all_idx.append(ix);inds.append(len(ix))
    # Keep sparse indices resident, materialize each mini-batch on GPU.
    indices=np.full((len(inds),max(inds)),9*480*512,dtype=np.int32)
    for i,ix in enumerate(all_idx): indices[i,:len(ix)]=ix
    print('data',len(targets),indices.shape,classes,flush=True)
    return classes,groups,torch.from_numpy(indices).cuda(),torch.tensor(np.array(targets),device='cuda',dtype=torch.float32)

def train():
    torch.manual_seed(163);np.random.seed(163);random.seed(163)
    torch.set_num_threads(2)
    classes,groups,indices,targets=load()
    model=Center(nclass=len(classes)).cuda().to(memory_format=torch.channels_last)
    opt=torch.optim.AdamW(model.parameters(),lr=.002)
    sched=torch.optim.lr_scheduler.CosineAnnealingLR(opt,12,eta_min=.00015)
    amp=torch.amp.GradScaler('cuda')
    start=0;best=1e10;history=[]
    meta=dict(classes=classes,split='1b4b9ecd8487',architecture='Center-occ-v1',labels='geo-v1',code=os.environ['REV'],
              batch=8,accumulate=2,epochs=12,counts={k:len(v) for k,v in groups.items()})
    write('config.json',meta)
    if (out/'last.pt').exists():
        d=torch.load(out/'last.pt',map_location='cpu',weights_only=True)
        if d['meta']!=meta: raise ValueError('snapshot mismatch')
        model.load_state_dict(d['net']);opt.load_state_dict(d['opt']);sched.load_state_dict(d['sched']);amp.load_state_dict(d['amp'])
        start=d['epoch'];best=d['best'];history=d['history'];torch.set_rng_state(d['rng'])
    def batch(ids):
        ii=indices[ids].long()
        x=torch.zeros(len(ids),9*480*512+1,device='cuda')
        x.scatter_(1,ii,1.)
        return x[:,:-1].reshape(-1,9,480,512).contiguous(memory_format=torch.channels_last),targets[ids]
    for epoch in range(start,12):
        tic=time.time();model.train();opt.zero_grad(set_to_none=True)
        order=torch.tensor(groups['train'])[torch.randperm(len(groups['train']))].split(8)
        losses=[]
        for j,ids in enumerate(order):
            x,t=batch(ids)
            with torch.autocast('cuda',dtype=torch.float16): y=model(x)
            val=loss(y,t)
            if not torch.isfinite(val):raise FloatingPointError('loss')
            amp.scale(val/(1 if j==len(order)-1 and j%2==0 else 2)).backward()
            if j%2 or j==len(order)-1:
                amp.unscale_(opt);torch.nn.utils.clip_grad_norm_(model.parameters(),10.)
                amp.step(opt);amp.update();opt.zero_grad(set_to_none=True)
            losses.append(val.detach())
            if epoch==0 and j==1:write('smoke.json',dict(loss=val.item(),vram_mb=torch.cuda.max_memory_allocated()/1e6))
        sched.step();model.eval();metrics=[]
        with torch.no_grad():
            for ids in torch.tensor(groups['validation']).split(16):
                x,t=batch(ids);d=decode(model(x))
                err=torch.linalg.vector_norm(d['xy']-t[:,:2],dim=1)
                yaw=torch.rad2deg(torch.acos(torch.cos(d['angle']-t[:,6]).clamp(-1,1)))
                metrics.append(torch.stack([err,yaw,(d['logits'].argmax(1)==t[:,10]).float()],1))
        e,a,c=torch.cat(metrics).T
        score=(e.clamp(max=40).mean()+a.mean()/20).item()
        m=dict(epoch=epoch+1,loss=torch.stack(losses).mean().item(),center_p50_m=e.median().item(),
               center_p95_m=e.quantile(.95).item(),yaw_mae_deg=a.mean().item(),type_accuracy=c.mean().item(),
               objective=score,seconds=time.time()-tic,peak_mb=torch.cuda.max_memory_allocated()/1e6)
        history.append(m);print(m,flush=True)
        if score<best:
            best=score
            save('best.pt',dict(net=model.state_dict(),meta=meta,metrics=m))
        save('last.pt',dict(net=model.state_dict(),meta=meta,epoch=epoch+1,best=best,history=history,
                            opt=opt.state_dict(),sched=sched.state_dict(),amp=amp.state_dict(),rng=torch.get_rng_state()))
        write('metrics.json',history)
    best=torch.load(out/'best.pt',weights_only=True)
    model.load_state_dict(best['net'])
    with torch.no_grad(): assert torch.isfinite(model(batch([0])[0])).all()
    write('verified.json',best['metrics'])
if __name__=='__main__':train()
