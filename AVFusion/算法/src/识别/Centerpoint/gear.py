import torch
from torch import nn
import torch.nn.functional as F
from .net import block

class Gear(nn.Module):
    def __init__(self):
        super().__init__()
        self.backbone=nn.Sequential(block(9,16,2),block(16,32,2),block(32,48),block(48,64),block(64,64),nn.Conv2d(64,10,1))
        nn.init.constant_(self.backbone[-1].bias[0],-4.)
    def forward(self,x):
        return self.backbone(x)

def decode(y):
    b,c,h,w=y.shape
    flat=y.float().flatten(2)
    i=flat[:,0].argmax(1)
    q=flat[torch.arange(b,device=y.device),:,i]
    xy=(torch.stack([i%w,i//w],1)+q[:,1:3].sigmoid())*.16-7.68
    gear=torch.cat([xy,q[:,3:4]],1)
    return gear,q[:,4:7].clamp(-2,2).exp(),gear+q[:,7:10],q[:,0].sigmoid()

def loss(y,t):
    b,c,h,w=y.shape
    y=y.float()
    xy=(t[:,:2]+7.68)/.16
    v,u=torch.meshgrid(torch.arange(h,device=t.device),torch.arange(w,device=t.device),indexing='ij')
    d2=((torch.stack([u,v],-1)-xy.floor()[:,None,None])**2).sum(-1)
    ok=t[:,10].bool()
    hm=torch.exp(-d2/4.)*ok[:,None,None]
    p=y[:,0].sigmoid().clamp(1e-5,1-1e-5)
    focal=torch.where(hm==1,-(1-p)**2*torch.log(p),-p**2*(1-hm)**4*torch.log1p(-p)).sum()/b
    col,row=xy.long().clamp(0,w-1).T
    q=y[torch.arange(b,device=t.device),:,row,col]
    reg=F.smooth_l1_loss(q[:,1:3].sigmoid(),xy-xy.floor(),beta=.1,reduction='none').mean(1)
    shape=F.smooth_l1_loss(q[:,3:7],torch.cat([t[:,2:3],t[:,3:6].log()],1),beta=.05,reduction='none').mean(1)
    axle=F.smooth_l1_loss(q[:,7:10],t[:,6:9]-t[:,:3],beta=.02,reduction='none').mean(1)
    return focal+((reg*2+shape+axle*t[:,9])*ok).mean()
