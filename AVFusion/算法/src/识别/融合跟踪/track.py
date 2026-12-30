import numpy as np
from collections import Counter
def wrap(a):
    return (a+np.pi)%(2*np.pi)-np.pi

def family(label):
    return label.split('-')[0].removesuffix('F') if label!='MD-11F' else 'MD-11'

class Track:
    """Short-horizon causal filter. Drop stale evidence across track changes."""
    def __init__(self,classes):
        self.classes=classes;self.serial=0;self.last=None;self.logp=None
        self.v=np.zeros(2);self.n=0

    def select(self,boxes,t):
        stale=self.last is None or t-self.last>.8
        valid=[]
        for box in boxes:
            x,y=box['nose'][:2]
            if not (-12<x<196 and abs(y)<min(85,10+.55*max(0,x)) and box['score']>.10):continue
            cost=.2*(1-box['score'])+abs(y)*.002
            if not stale:
                dt=t-self.last
                err=np.linalg.norm(box['nose'][:2]-self.pos-self.v*dt)
                angle=abs(wrap(box['angle']-self.angle))
                if err>5+dt*10 or angle>1.2:continue
                cost+=err*.08+angle*.2
            valid.append((cost,box))
        valid.sort(key=lambda q:q[0])
        if not valid:return None,'NO_TARGET'
        if len(valid)>1 and valid[1][0]-valid[0][0]<.04:return None,'AMBIGUOUS'
        b=valid[0][1]
        if stale:
            self.n=0;self.serial+=1;self.v=np.zeros(2);self.logp=None
            self.angle=b['angle'];self.recent=[]
        else:
            velocity=(b['nose'][:2]-self.pos)/(t-self.last)
            self.v=.75*self.v+.25*np.clip(velocity,-10,10)
            self.angle=wrap(self.angle+.55*wrap(b['angle']-self.angle))
        self.pos=b['nose'][:2];self.last=t;self.n+=1
        if self.n<2:return None,'ACQUIRING'
        return b,'LOCKED'

    def classify(self,lp,vp=None,visual_quality=0.):
        w=0 if vp is None else min(.55,max(0.,visual_quality))
        s=np.log(np.clip(lp,1e-7,1))*(1-w)
        conflict=False
        if w:
            s+=w*np.log(np.clip(vp,1e-7,1))
            conflict=lp.max()>.9 and vp.max()>.9 and family(self.classes[lp.argmax()])!=family(self.classes[vp.argmax()])
        self.logp=s if self.logp is None else .8*self.logp+.2*s
        p=np.exp(self.logp-self.logp.max());p/=p.sum()
        order=p.argsort()[::-1]
        top=self.classes[order[0]]
        fam=Counter()
        for key,score in zip(self.classes,p):fam[family(key)]+=float(score)
        f,prob=fam.most_common(1)[0]
        label=top if p.max()>=.85 and p[order[0]]-p[order[1]]>=.2 else None
        self.recent.append((label,f if prob>=.85 else None,conflict))
        self.recent=self.recent[-3:]
        is_conflict=sum(r[2] for r in self.recent)>=2
        sub=label if len(self.recent)==3 and all(r[0]==label for r in self.recent) and not is_conflict else None
        f=f if len(self.recent)==3 and all(r[1]==f for r in self.recent) and not is_conflict else None
        return dict(label=sub or f or 'UNKNOWN',level='SUBTYPE' if sub else 'MODEL' if f else 'UNKNOWN',
            subtype=sub,family=f,state='CONFLICT' if is_conflict else 'CONFIRMED' if f else 'CANDIDATE',
            confidence=None,uncalibrated_score=float(p.max()) if sub else prob if f else None,
            top_k=fam.most_common(3) if f and not sub else [[self.classes[i],float(p[i])] for i in order[:3]],
            weights_v_l=[w,1-w],evidence_age_ms=0)
