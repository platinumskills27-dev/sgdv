"""Relay measured stage milestones to the user's existing receipt-checked notifier."""
from pathlib import Path
import json,subprocess as sp,time,os
W=Path(os.environ['WORK'])
agent=Path.home()/'mingqi_workspace/agent_sessions'
notifier=agent/'avfusion_notify.py'
watch={
 'P13':('鄂州训练清单与首轮训练准备','lidar'),
 'P14':('CenterPoint 整机训练','body'),
 'P15':('鼻轮两折交叉预测与训练','gear'),
 'P16':('相机训练图像与投影标签','vision'),
 'P17':('YOLO26 飞机检测训练','detect'),
 'P18':('YOLO26 子型号分类训练','classify')}
def sent(p,n):
    return (agent/'avfusion_receipts'/f'avf-v12-261225-{p}-{n}.json').is_file()
def send(p,n,txt):
    if sent(p,n):return
    sp.run(['/usr/bin/python3',str(notifier),p,str(n),txt],env=dict(os.environ,AVF_STAGE_TITLE=watch[p][0]),check=True,timeout=180)
    if not sent(p,n):raise RuntimeError('missing receipt')
while True:
    try:
        state=json.loads(sp.check_output([str(Path.home()/'.local/bin/wellocean'),'cd /data/AVFusion~/算法/Model/派生标签/lat-261230-v1 && python3 -c \'import json,glob; print(json.dumps([json.load(open(x)) for x in glob.glob("status-*.json")]))\''],timeout=30))
        progress={s['task']:s for s in state}
        for p,(title,key) in watch.items():
            if sent(p,100):continue
            if key in ('lidar','vision'):
                if key=='vision' and not sent(p,0):continue
                if not (W/(key+'.sent')).exists():continue
                n=int((W/(key+'.sent')).read_text())
                pct=40+60*n/1080 if p=='P13' else 100*n/1080
                txt=f'白名单 {n}/1080 组已提取并传至 wellocean，未使用测试组。'
            elif key in progress:
                s=progress[key]
                pct=100*s['done']/s['total']
                txt=s['message']
            else:continue
            for mark in range(0,101,10):
                if mark<=pct:send(p,mark,txt)
        if all(sent(p,100) for p in watch):break
    except Exception as e: print(time.ctime(),repr(e),flush=True)
    time.sleep(15)
