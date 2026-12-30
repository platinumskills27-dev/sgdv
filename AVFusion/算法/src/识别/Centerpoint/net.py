"""Compact CenterPoint-style heatmaps on sparse height occupancy."""
import torch
from torch import nn
import torch.nn.functional as F

def block(i,o,stride=1):
    return nn.Sequential(nn.Conv2d(i,o,3,stride,1,bias=False),nn.BatchNorm2d(o),nn.SiLU())

class Center(nn.Module):
    def __init__(self,channels=9,nclass=13):
        super().__init__()
        self.backbone=nn.Sequential(block(channels,24,2),block(24,32,2),block(32,48),block(48,64,2),
                                    block(64,80),block(80,96),block(96,96))
        self.head=nn.Sequential(block(96,64),nn.Conv2d(64,13+nclass,1))
        nn.init.constant_(self.head[-1].bias[:2],-3.5)
    def forward(self,x):
        return self.head(self.backbone(x))

def decode(y):
    b,c,h,w=y.shape
    flat=y.float().flatten(2)
    idx=flat[:,0].argmax(1)
    q=flat[torch.arange(b,device=y.device),:,idx]
    uv=torch.stack([idx%w,idx//w],1)+q[:,2:4].sigmoid()
    xy=uv*3.2+uv.new_tensor([-8.,-96.])
    return dict(xy=xy,z=q[:,4]*10,size=q[:,5:8].clamp(-3,3).exp()*q.new_tensor([60.,55.,17.]),
                angle=torch.atan2(q[:,8],q[:,9]),nose=torch.cat([xy+q[:,10:12]*35,q[:,12:13]*5],1),
                logits=q[:,13:],score=q[:,0].sigmoid())

def loss(y,t):
    b,c,h,w=y.shape
    y=y.float()
    device=t.device
    xy=(t[:,:2]+t.new_tensor([8.,96.]))/3.2
    nose=(t[:,7:9]+t.new_tensor([8.,96.]))/3.2
    v,u=torch.meshgrid(torch.arange(h,device=device),torch.arange(w,device=device),indexing='ij')
    centers=torch.stack([xy,nose],1).floor()
    d2=((torch.stack([u,v],-1)-centers[:,:,None,None])**2).sum(-1)
    hm=torch.exp(-d2/6.)
    p=y[:,:2].sigmoid().clamp(1e-5,1-1e-5)
    focal=torch.where(d2==0,-(1-p)**2*torch.log(p),-p**2*(1-hm)**4*torch.log1p(-p)).sum()/b
    col,row=xy.long().T
    q=y[torch.arange(b,device=device),:,row,col]
    reg=F.smooth_l1_loss(q[:,2:4].sigmoid(),xy-xy.floor(),beta=.1)
    size=(t[:,3:6]/t.new_tensor([60.,55.,17.])).log()
    shape=F.smooth_l1_loss(q[:,5:8],size,beta=.05)+F.smooth_l1_loss(q[:,4],t[:,2]/10,beta=.05)
    angle=F.mse_loss(q[:,8:10],torch.stack([t[:,6].sin(),t[:,6].cos()],1))
    offset=F.smooth_l1_loss(q[:,10:13],torch.cat([(t[:,7:9]-t[:,:2])/35,t[:,9:10]/5],1),beta=.05)
    cls=F.cross_entropy(q[:,13:],t[:,10].long())
    return focal+2*reg+shape+2*angle+2*offset+.4*cls
