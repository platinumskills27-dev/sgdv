"""Causal single-stand prototype. Inputs are a complete scan and an optional RGB camera frame."""
import numpy as np,cv2,json,torch,hashlib,time
from pathlib import Path
from ultralytics import YOLO
from .激光轮廓判断 import Decision, observation, POLICY_SHA
from .Centerpoint.net import Center,decode
from .Centerpoint.gear import Gear,decode as decode_gear
from .融合跟踪.track import Track,wrap
from .预处理.bev import voxelize
from .预处理.local import bins,crop
from .接地定位.ground import measure,publish

def tensor(indices,h,w):
    a=torch.zeros(9*h*w,device='cuda')
    a[indices]=1
    return a.reshape(1,9,h,w)

def box(center,size,yaw):
    return dict(center_s_m=center.tolist(),size_lwh_m=size.tolist(),axes='BODY',yaw_deg=float(np.rad2deg(wrap(yaw))))

def corners(b):
    c,s=np.cos(np.deg2rad(b['yaw_deg'])),np.sin(np.deg2rad(b['yaw_deg']))
    points=(np.indices((2,2,2)).reshape(3,-1).T-.5)*b['size_lwh_m']
    return points@np.array([[c,s,0],[-s,c,0],[0,0,1]])+b['center_s_m']

def overlap(p,q):
    def area(a):return max(0,a[2]-a[0])*max(0,a[3]-a[1])
    inter=area([max(p[0],q[0]),max(p[1],q[1]),min(p[2],q[2]),min(p[3],q[3])])
    return inter/max(1,area(p)+area(q)-inter)

class Engine:
    def __init__(self,root,cal,cam,bundle='avf-002'):
        root=Path(root)
        if bundle not in ('avf-001','avf-002'):
            raise ValueError('Unsupported bundle')
        manifest=json.loads((root/(bundle+'.json')).read_text())
        if manifest['bundle_id']!=bundle:
            raise ValueError('Bundle mismatch')
        self.contour = Decision() if bundle=='avf-002' else None
        if self.contour and (manifest['plane_sha256']!=self.contour.lib.sha256 or
                             manifest['policy_sha256']!=POLICY_SHA):
            raise ValueError('Incompatible PlaneLib or policy')
        files={}
        for name,meta in manifest['files'].items():
            p=root/meta['path']
            if hashlib.sha256(p.read_bytes()).hexdigest()!=meta['sha256']:raise ValueError(name)
            files[name]=p
        self.classes=manifest['classes']
        self.track=Track(self.classes)
        self.full=Center(nclass=len(self.classes))
        self.gear=Gear()
        for obj,name in [(self.full,'body.pt'),(self.gear,'gear.pt')]:
            obj.load_state_dict(torch.load(files[name],weights_only=True,map_location='cpu')['net'])
            obj.eval().cuda()
        self.det=YOLO(str(files['detect.pt']))
        self.cls=YOLO(str(files['classify.pt']))
        self.order=[manifest['visual'].index(k) for k in self.classes]
        self.L=np.array(cal['T_stand_from_lidar'],'f')
        self.C=np.linalg.inv(np.array(cal['T_stand_from_camera']))
        for M in (self.L,self.C):
            if M.shape!=(4,4) or not np.allclose(M[:3,:3].T@M[:3,:3],np.eye(3),atol=1e-4) or np.linalg.det(M[:3,:3])<.999:
                raise ValueError('rotation')
        if not np.allclose(self.C@self.L,cal['T_camera_from_lidar'],atol=1e-3):raise ValueError('extrinsics')
        self.K=np.array(cam['K'],float); self.D=np.array(cam['distortion'],float)
        self.wh=cam['image_size']

    def project(self,b):
        v=corners(b)@self.C[:3,:3].T+self.C[:3,3]
        if np.any(v[:,2]<=0):return None
        p=cv2.projectPoints(v,np.zeros(3),np.zeros(3),self.K,self.D)[0].reshape(-1,2)
        q=np.clip(np.r_[np.floor(p.min(0)),np.ceil(p.max(0))],0,self.wh*2).astype(int)
        return q.tolist() if np.all(q[2:]>q[:2]) else None

    def vision(self,image,b,allowed=None):
        roi=self.project(b)
        if image is None or roi is None or (image.shape[1],image.shape[0])!=tuple(self.wh):return None,None,0.
        boxes=self.det.predict(image,device=0,imgsz=448,conf=.15,verbose=False,save=False)[0].boxes
        opts=sorted([(overlap(roi,z[:4]),z.tolist()) for z in boxes.data.cpu().numpy()],reverse=True)
        if not opts or opts[0][0]<.08 or len(opts)>1 and opts[0][0]-opts[1][0]<.05:return None,None,0.
        _,z=opts[0]
        x,y,a,d=map(int,z[:4]);w=a-x;h=d-y
        if min(w,h)<12:return None,None,0.
        if allowed is not None and (len(allowed)<2 or not set(allowed).issubset(self.classes)):
            return [x,y,a,d],None,0.
        cut=image[max(0,y-h//8):d+h//8,max(0,x-w//12):a+w//12]
        patch=np.full((224,224,3),114,np.uint8)
        scale=224/max(cut.shape[:2])
        crop_img=cv2.resize(cut,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
        H,W=crop_img.shape[:2];u,v=(224-H)//2,(224-W)//2
        patch[u:u+H,v:v+W]=crop_img
        p=self.cls.predict(patch,device=0,verbose=False,save=False,imgsz=224)[0].probs.data.cpu().numpy()
        return [x,y,a,d],p[self.order],.55*z[4]

    def aircraft(self,q):
        y=self.full(tensor(voxelize(q),480,512))
        hm=y[:,0:1]
        maxima=hm==torch.nn.functional.max_pool2d(hm,5,1,2)
        vals,ix=hm.masked_fill(~maxima,-1e4).flatten().topk(4)
        preds=y.expand(4,-1,-1,-1).clone()
        preds[:,0].fill_(-1e4)
        preds[:,0].flatten(1).scatter_(1,ix[:,None],vals[:,None])
        d=decode(preds)
        d['logits']=d['logits'].softmax(-1)
        a={k:v.cpu().numpy() for k,v in d.items()}
        return [{k:v[i] for k,v in a.items()} for i in range(4) if a['score'][i]>.1]

    @torch.inference_mode()
    def run(self,t,scan,image):
        empty=dict(track_id=None,aircraft=None,nose_gear=None)
        if scan is None:
            if self.contour:self.contour.reset()
            return dict(status='INPUT_INVALID',reasons=['LIDAR_MISSING'],**empty)
        xyz,refl,ts,_=scan
        q=xyz@self.L[:3,:3].T+self.L[:3,3]
        b,state=self.track.select(self.aircraft(q),t)
        if b is None:
            if self.contour:self.contour.reset()
            return dict(status='AMBIGUOUS' if state=='AMBIGUOUS' else 'NO_TARGET',reasons=[state],**empty)
        yaw=self.track.angle
        body=box(np.r_[b['xy'],b['z']],b['size'],b['angle'])
        points,center,R=crop(q,refl,ts-t,[*b['nose'],yaw])
        g,s,a,conf=[z[0].cpu().numpy() for z in decode_gear(self.gear(tensor(bins(points),384,384)))]
        evidence=measure(points,g,s,a,conf)
        contact,reason=publish(evidence)
        def world(p):return np.r_[center+R@p[:2],p[2]]
        point=world(np.asarray(contact)).tolist() if contact is not None else None
        gb=box(world(g),s,yaw) if conf>=.1 and evidence['reason']!='INSUFFICIENT_TIRE_SUPPORT' else None
        gp=self.project(gb) if gb and image is not None else None
        gear=dict(category='NOSE_WHEEL_GROUP',score_3d=float(conf) if gb else None,bbox_3d=gb,
            bbox_2d_xyxy_px=gp,bbox_2d_source='PROJECTED' if gp else None,
            visibility='BOTH_TIRES' if point else 'UNKNOWN',
            contact=dict(state='MEASURED' if point else 'UNAVAILABLE',definition='AXLE_MIDPOINT_NORMAL_PROJECTION',
                point_s_m=point,sigma_xyz_m=None,ground_source='LOCAL_FIT' if point else None,
                reason=None if point else reason))
        if self.contour is None:
            pixel,visual,w=self.vision(image,body)
            kind=self.track.classify(b['logits'],visual,w)
        else:
            # Only observed points and a supported gear center enter the shape check.
            axle=gb['center_s_m'] if gb and evidence['axis'] is not None else None
            obs=observation(q,b['nose'],yaw,axle)
            audit=self.contour.candidates(self.track.serial,t,obs)
            pixel,visual,_=self.vision(image,body,audit['candidates'])

            def restricted(names):
                if not set(names).issubset(self.classes):
                    return {}
                if visual is None:
                    return None
                return {name:float(visual[self.classes.index(name)]) for name in names}

            kind=self.contour.resolve(audit,restricted)
        aircraft=dict(category='AIRCRAFT',bbox_3d=body,score_3d=float(b['score']),bbox_2d_xyxy_px=pixel,
                      bbox_2d_source='DETECTED' if pixel else None,nose_anchor_s_m=b['nose'].tolist(),
                      heading_deg=float(np.rad2deg(yaw)),heading_state='MEASURED',heading_sigma_deg=None,type=kind)
        reasons=[] if point else [reason]
        if pixel is None:reasons.append('CAMERA_MISSING' if image is None else 'NO_VISUAL_MATCH')
        if kind['label']=='UNKNOWN':reasons.append('TYPE_UNCONFIRMED')
        return dict(status='PARTIAL' if reasons else 'OK',reasons=reasons+['UNCERTAINTY_UNCALIBRATED','SCAN_UNCOMPENSATED'],
                    aircraft=aircraft,nose_gear=gear,track_id=f'ac-{self.track.serial:03d}')
