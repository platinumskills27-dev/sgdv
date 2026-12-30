"""Local validated progress relay. No media or datasets leave the project."""
import json,subprocess as sp,time,sys
from pathlib import Path
notify=Path.home()/'mingqi_workspace/agent_sessions/avfusion_notify.py'
run=sys.argv[1]
stage=sys.argv[2]
if stage=='P3':
    d='算法/Model/Centerpoint/整机/runs/'+run
elif stage=='P5':
    d='算法/Model/Centerpoint/鼻轮/runs/'+run
else: raise ValueError(stage)
def send(p,msg):
    sp.run(['python3',str(notify),stage,str(p),msg],check=True)
def metric(m):
    if stage=='P5':
        return f"验证集有局部点支持的 {m['supported']}/{m['total']} 个时刻，轮组中心误差中位数 {100*m['gear_p50_m']:.1f} cm，P95 {100*m['gear_p95_m']:.1f} cm。该误差用于轮组检测，不代表接地精度。"
    return f"验证集整机中心误差中位数 {m['center_p50_m']:.2f} m，航向平均绝对误差 {m['yaw_mae_deg']:.2f}°，激光单路机型准确率 {m['type_accuracy']:.1%}。"
seen=0
start,total,title=(30,12,'整机') if stage=='P3' else (40,10,'鼻轮')
for _ in range(1800):
    r=sp.run(['算法/Model/host.sh',f'cd "{d}" && if test -s verified.json; then echo verified; cat verified.json; else echo training; cat metrics.json; fi'],capture_output=True,text=True)
    if r.returncode:time.sleep(4);continue
    status,body=r.stdout.split('\n',1)
    if status=='verified':
        m=json.loads(body)
        history=json.loads(sp.check_output(['算法/Model/host.sh',f'cat "{d}/metrics.json"']))
    else:history=json.loads(body)
    for i in range(seen+1,len(history)//2+1):
        send(start+i*10,f'已完成 {2*i}/{total} 轮。'+metric(history[2*i-1]))
        seen=i
    if status=='verified':
        send(100,f"{title}基线完成并重载通过。按验证集选取第 {m['epoch']} 轮。"+metric(m)+'训练使用仿真标定，独立验收另行进行。')
        break
    time.sleep(3)
