from pathlib import Path
import shutil,torch,hashlib,json,os
root=Path('算法/Model')
target=Path('算法/ModelResult')
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def export():
    files={}
    tasks=[('Centerpoint','整机','full-001','best.pt','body.pt'),('Centerpoint','鼻轮','gear-001','best.pt','gear.pt'),
           ('YOLO','飞机检测','visual-001','weights/best.pt','detect.pt'),('YOLO','机型分类','visual-001','weights/best.pt','classify.pt')]
    classes=None
    for group,name,run,file,dest in tasks:
        folder=root/group/name/'runs'/run
        meta=json.loads((folder/'verified.json').read_text())
        source=folder/file
        h=sha(source)
        if group=='YOLO' and h!=meta['sha256']:raise ValueError(name)
        if dest=='body.pt':classes=torch.load(source,weights_only=True,map_location='cpu')['meta']['classes']
        if dest=='classify.pt':
            vis=[meta['classes'][str(i)] for i in range(len(meta['classes']))]
            if set(classes)!=set(vis):raise ValueError((classes,vis))
        out=target/group/'v001'/dest
        out.parent.mkdir(parents=True,exist_ok=True)
        if out.exists() and sha(out)!=h: raise FileExistsError(out)
        if not out.exists():shutil.copyfile(source,out)
        assert sha(out)==h
        files[dest]=dict(path=str(out.relative_to(target)),sha256=h,task=name,run=run)
    manifest=dict(bundle_id='avf-001',schema_version='1.2',classes=classes,visual=vis,files=files,
        period_ms=200,split='1b4b9ecd8487',frame='FIRST_STOP_CENTERLINE_INTERSECTION',
        body=dict(x0=-8,y0=-96,cell=.4),gear=dict(cell=.04,window=7.68),
        class_state='uncalibrated',status='experimental')
    p=target/'avf-001.json'
    if p.exists() and json.loads(p.read_text())!=manifest: raise FileExistsError(p)
    if not p.exists():p.write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    print(classes,vis)
if __name__=='__main__':export()
