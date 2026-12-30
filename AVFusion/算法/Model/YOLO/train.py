"""Train the two visual tasks sequentially on wellocean. Keep all artifacts below /data."""
from pathlib import Path
import json,os,torch,sys,hashlib
from ultralytics import YOLO

base=Path.cwd()/'算法/Model/YOLO'
ram=Path('/dev/shm/avfusion-visual-v2')
run=os.environ.get('AVF_VIS_RUN','visual-001')
detect=base/'飞机检测'/'runs'/run
cls=base/'机型分类'/'runs'/run
def record(p,d):
    p.parent.mkdir(exist_ok=True,parents=True)
    t=p.with_suffix('.tmp')
    t.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False))
    t.replace(p)

def verify(model,folder):
    path=folder/'weights/best.pt'
    test=YOLO(str(path))
    r=test.predict(source=str(next((ram/'detect/images/val').glob('*.jpg'))),verbose=False,device=0,save=False)
    if len(r)!=1: raise ValueError('reload failed')
    record(folder/'verified.json',dict(classes=test.names,task=test.task,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                metrics={k:float(v) for k,v in model.trainer.metrics.items()},revision=os.environ['REV']))

def task(det):
    folder=detect if det else cls
    if (folder/'verified.json').exists():return
    latest=folder/'weights/last.pt'
    pretrained=Path.home()/'mingqi_workspace/AB/09_YOLO26/yolo26n.pt'
    data=ram/'aircraft.yaml'
    data.write_text(f'path: {ram}/detect\ntrain: images/train\nval: images/val\nnames: [aircraft]\n')
    model=YOLO(str(latest) if latest.exists() else str(pretrained) if det else 'yolo26n-cls.yaml')
    if not det and not latest.exists():model.load(str(detect/'weights/best.pt'))
    def callback(t):
        record(folder/'progress.json',dict(epoch=t.epoch+1,metrics={k:float(v) for k,v in t.metrics.items()},total=t.epochs))
    model.add_callback('on_fit_epoch_end',callback)
    opts=dict(data=str(data if det else ram/'cls'),project=str(folder.parent),name=run,
        exist_ok=True,epochs=8,batch=24 if det else 48,device=0,workers=4,imgsz=448 if det else 224,
        save=True,save_period=4,cache=False,plots=False,amp=det,optimizer='AdamW',lr0=.001,
        patience=12,seed=125,verbose=False,deterministic=True,pretrained=False,
        warmup_epochs=1.,scale=.12 if det else .05,translate=.03,fliplr=.25,erasing=.02,auto_augment=None,
        mosaic=.0,close_mosaic=0,cos_lr=True,freeze=None)
    if latest.exists():model.train(resume=True)
    else:model.train(**opts)
    verify(model,folder)
    del model
    torch.cuda.empty_cache()

if __name__=='__main__':
    assert str(base).startswith('/data/AVFusion')
    for stage in ('train','val'):
        assert len(list((ram/'cls'/stage).glob('*')))==13
        assert len(list((ram/'detect/images'/stage).glob('*.jpg')))==len(list((ram/'detect/labels'/stage).glob('*.txt')))
    task(True)
    task(False)
