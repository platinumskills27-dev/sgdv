"""Generate out-of-fold, first-stage-only search windows for local supervision."""
from .train import load,Center,ROOT,features,torch,loss,decode,json,np
from pathlib import Path

def main():
    torch.set_num_threads(2);torch.manual_seed(81)
    classes,groups,indices,t=load()
    paths=[];folds=[]
    for role in ('train','validation'):
        for j,path in enumerate(sorted((features/role).rglob('samples.npz'))):
            with np.load(path) as d:
                for name in d.files:
                    paths.append(str(path.parent.relative_to(features))+'/'+name[1:])
                    folds.append(j%2 if role=='train' else 2)
    assert len(paths)==len(t)
    def dense(ids):
        ix=indices[ids].long()
        x=torch.zeros(len(ids),9*480*512+1,device='cuda')
        x.scatter_(1,ix,1.)
        return x[:,:-1].reshape(-1,9,480,512).contiguous(memory_format=torch.channels_last)
    out=ROOT/'runs'/'windows-001'
    out.mkdir(parents=True,exist_ok=True)
    for fold in [0,1,2]:
        model=Center().cuda().to(memory_format=torch.channels_last)
        test=np.where(np.array(folds)==fold)[0]
        if fold==2:
            net=torch.load(ROOT/'runs/full-001/best.pt',weights_only=True)
            if classes!=net['meta']['classes']: raise ValueError('classes')
            model.load_state_dict(net['net'])
        else:
            train=np.where(np.array(folds)==1-fold)[0]
            if set('/'.join(paths[i].split('/')[:-1]) for i in test)&set('/'.join(paths[i].split('/')[:-1]) for i in train):raise ValueError('leakage')
            opt=torch.optim.AdamW(model.parameters(),lr=.002)
            sched=torch.optim.lr_scheduler.CosineAnnealingLR(opt,6)
            for epoch in range(6):
                for ii in torch.randperm(len(train)).split(12):
                    ids=train[ii.numpy()]
                    opt.zero_grad(set_to_none=True)
                    with torch.autocast('cuda',dtype=torch.bfloat16):y=model(dense(ids))
                    val=loss(y,t[ids]);val.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(),10.)
                    opt.step()
                sched.step()
            torch.save(model.state_dict(),out/f'exclude{fold}.pt')
        model.eval()
        records={}
        with torch.no_grad():
            for ids in np.array_split(test,(len(test)+15)//16):
                d=decode(model(dense(ids)))
                data=torch.cat([d['nose'],d['angle'][:,None],d['score'][:,None]],1).cpu().numpy()
                for i,x in zip(ids,data):records[paths[i]]=x.tolist()
        (out/f'{fold}.json').write_text(json.dumps(records,allow_nan=False))
        print('fold',fold,len(records),flush=True)

if __name__=='__main__':main()
