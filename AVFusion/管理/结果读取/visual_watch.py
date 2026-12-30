import subprocess as sp,json,time,sys
from pathlib import Path
notify=Path.home()/'mingqi_workspace/agent_sessions/avfusion_notify.py'
def send(mark,text):
    sp.run(['python3',str(notify),'P4',str(mark),text],check=True)
for title,start in [('飞机检测',20),('机型分类',60)]:
    d='算法/Model/YOLO/'+title+'/runs/'+sys.argv[1]
    for i in range(1,5):
        file='progress.json' if i<4 else 'verified.json'
        for _ in range(900):
            r=sp.run(['算法/Model/host.sh',f'cat {d}/{file}'],capture_output=True,text=True)
            if r.returncode==0:
                data=json.loads(r.stdout)
                if i==4 or data['epoch']>=i*2:break
            time.sleep(4)
        else:raise TimeoutError(title)
        values=data['metrics']
        metrics='，'.join(f'{k.removeprefix("metrics/")} {v:.3f}' for k,v in values.items() if k.startswith('metrics/') and ('mAP' in k or 'accuracy_top1' in k))
        label='已重载最优权重。' if i==4 else ''
        send(start+i*10,f'YOLO26 {title}已完成 {i*2}/8 轮。{label}验证指标 {metrics}。')
