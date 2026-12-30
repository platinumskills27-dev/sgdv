"""Frozen, train-only AVFusion experiments. No validation/test loader or promotion."""
from pathlib import Path
import os,time,json,hashlib,random,sys
import torch,numpy as np
from 算法.src.识别.Centerpoint.net import Center,loss,decode
from 算法.src.识别.Centerpoint.gear import Gear,loss as gear_loss
from 算法.src.识别.预处理.local import bins,rotation

BASE=Path('/data/AVFusion~/算法/Model')
W=BASE/'派生标签/joint-261230-v2'
from lock import HASH,COUNT,RUN
def check(flag,text):
    if not flag:raise ValueError(text)
raw=(W/'manifest.json').read_bytes()
check(hashlib.sha256(raw).hexdigest()==HASH,'manifest')
S=json.loads(raw)
items=S['train']
check(S['run']==RUN and len(items)==len(set(x['id'] for x in items))==COUNT,'count')
for x in items:
    check(x['key']==x['airport']+'/'+x['batch']+'/'+x['number'] and x['key'].replace('/','__')==x['id'],'identity')
    check(not (x['airport']=='ZHEC' and x['stand']=='346') and not any(t in x['batch'] for t in ('Blind','TEST')),'isolation')
classes=S['classes']
check(classes==sorted(set(x['model'] for x in items)),'classes')
def write(p,d):
    tmp=p.with_name(p.name+'.tmp')
    if p.suffix=='.pt':torch.save(d,tmp)
    else:tmp.write_text(json.dumps(d,ensure_ascii=False,allow_nan=False,indent=2))
    tmp.replace(p)
def progress(task,done,total,message):
    write(W/f'status-{task}.json',dict(task=task,done=done,total=total,message=message))
def load_case(i,kind):
    k=items[i]['id']
    p=W/kind/(k+'.npz')
    until=time.monotonic()+3600
    while not p.is_file():
        if time.monotonic()>until:raise TimeoutError(k)
        time.sleep(2)
    with np.load(p,allow_pickle=False) as data:
        check(str(data['manifest'])==HASH and str(data['case'])==k,'identity')
        return {n:data[n] for n in data.files if n[0] in ('x','y') and n[1:].isdigit()}
def batches(cases,kind):
    X=[];Y=[]
    for i in cases:
        d=load_case(i,kind)
        for key in d:
            if not key.startswith('x'):continue
            x=d[key];y=d['y'+key[1:]]
            if kind=='lidar':
                check(classes[int(y[-1])]==items[i]['model'] and -8<=y[0]<196.8 and abs(y[1])<96,'label')
            X.append(x);Y.append(y)
    check(len(X)>0,'no samples')
    return X,np.stack(Y)
def tensor(X,hw):
    pad=9*hw[0]*hw[1]
    ix=np.full((len(X),max(map(len,X))),pad,np.int32)
    for row,x in enumerate(X):ix[row,:len(x)]=x
    a=torch.zeros((len(ix),pad+1),device='cuda')
    a.scatter_(1,torch.as_tensor(ix,device='cuda',dtype=torch.long),1.)
    return a[:,:-1].reshape(-1,9,*hw).contiguous(memory_format=torch.channels_last)
def fit(tag,indices,epochs,seed,task,offset,total):
    gear=tag=='gear'
    dest=BASE/'Centerpoint'/('鼻轮' if gear else '整机')/'runs'/(RUN+'-'+tag)
    dest.mkdir(parents=True,exist_ok=True)
    torch.manual_seed(seed)
    model=(Gear() if gear else Center(nclass=len(classes))).cuda().to(memory_format=torch.channels_last)
    fn=gear_loss if gear else loss
    hw=(384,384) if gear else (480,512)
    batch,acc=(6,4) if gear else (4,4)
    opt=torch.optim.AdamW(model.parameters(),lr=.002)
    sched=torch.optim.lr_scheduler.CosineAnnealingLR(opt,epochs,eta_min=.00015)
    config=dict(tag=tag,manifest=HASH,classes=classes,ids=[items[j]['id'] for j in indices],epochs=epochs,
                seed=seed,optimizer='AdamW',lr=.002,amp='bf16',microbatch=batch,accumulate=acc,weight_init='scratch',
                validation=False,automatic_promotion=False)
    write(dest/'config.json',config)
    begin=step=0
    if (dest/'last.pt').exists():
        ck=torch.load(dest/'last.pt',weights_only=True,map_location='cpu')
        check(ck['config']==config,'resume mismatch')
        model.load_state_dict(ck['net']);opt.load_state_dict(ck['opt']);sched.load_state_dict(ck['sched'])
        begin,step=ck['epoch'],ck['step']
    if begin==epochs:return model.eval()
    cache={}
    for epoch in range(begin,epochs):
        model.train()
        rng=random.Random(seed+epoch)
        order=list(indices)
        if epoch:rng.shuffle(order)
        running=0.;samples=0;num=0;covered=0
        for start in range(0,len(order),60):
            group=order[start:start+60]
            for i in group:
                if i not in cache:cache[i]=batches([i],'gear' if gear else 'lidar')
            X=[x for i in group for x in cache[i][0]]
            Y=np.concatenate([cache[i][1] for i in group])
            idx=list(range(len(X)));rng.shuffle(idx)
            for j in range(0,len(idx),batch*acc):
                ids=idx[j:j+batch*acc]
                opt.zero_grad(set_to_none=True)
                total_loss=0.
                for z in range(0,len(ids),batch):
                    part=ids[z:z+batch]
                    xx=tensor([X[n] for n in part],hw)
                    t=torch.as_tensor(Y[part],device='cuda',dtype=torch.float32)
                    with torch.autocast('cuda',dtype=torch.bfloat16):pred=model(xx)
                    val=fn(pred,t)
                    check(torch.isfinite(val).item(),'loss')
                    (val*(len(part)/len(ids))).backward()
                    total_loss+=val.item()*len(part)
                norm=torch.nn.utils.clip_grad_norm_(model.parameters(),10.,error_if_nonfinite=True)
                opt.step();step+=1
                running+=total_loss;samples+=len(ids)
                if step==1 or step%50==0:
                    rec=dict(task=tag,epoch=epoch+1,step=step,samples=samples,loss=total_loss/len(ids),
                             mean_loss=running/samples,grad_norm=float(norm),peak_mb=torch.cuda.max_memory_allocated()/1e6,
                             ids=[items[i]['id'] for i in group])
                    print(tag,step,samples,round(rec['loss'],5),round(rec['mean_loss'],5),flush=True)
                    write(dest/'progress.json',rec)
                    if step==1:write(dest/'first_step.json',rec)
            covered+=len(group)
            progress(task,offset+epoch+covered/len(order)-1e-6,total,
                    f'{tag} 第 {epoch+1}/{epochs} 轮，已处理 {covered}/{len(order)} 组，累计更新 {step} 步，训练均值损失 {running/samples:.4f}。')
        sched.step()
        ck=dict(epoch=epoch+1,step=step,net=model.state_dict(),opt=opt.state_dict(),sched=sched.state_dict(),config=config)
        write(dest/'last.pt',ck)
        write(dest/f'epoch-{epoch+1:02d}.json',dict(epoch=epoch+1,samples=samples,mean_loss=running/samples,step=step))
        print('saved',tag,epoch+1,samples,running/samples,flush=True)
    write(dest/'final.pt',dict(net=model.state_dict(),config=config,epoch=epochs))
    progress(task,offset+epochs,total,f'{tag} 已训练 {epochs} 轮，累计 {step} 步，末轮训练损失 {running/samples:.4f}。权重已单独保存，未使用测试集。')
    return model.eval()

if __name__=='__main__':
    torch.set_num_threads(2)
    torch.cuda.set_per_process_memory_fraction(.35)
    print(torch.cuda.get_device_name(),HASH,len(items),classes,flush=True)
    if sys.argv[1]=='body':
        progress('body',0,12,f'开始整机激光训练。{COUNT} 组，{len(classes)} 类，从随机初始化开始，仅用白名单训练数据。')
        fit('body',range(len(items)),12,231,'body',0,12)
