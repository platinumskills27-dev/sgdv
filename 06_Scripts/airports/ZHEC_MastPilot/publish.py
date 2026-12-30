from delivery import *
guard(M)
R=M/'Reg'/B
t=Path(ram)
s=Share()
checks=get(R/'QA/ingest-0001.json')
v=get(R/'0001/verified.json')
assert v['matched']==768 and v['frames']==900
def upload(f,p):
 dst=p.relative_to(M)
 h=digest(f)
 put_file(M,dst,f,h,s)
 checks[str(dst)]=h
def add(p,data):
 if not p.exists():write(p,data)
 assert p.read_text()==data
 checks[str(p.relative_to(M))]=digest(p)
for name in ('support.png','mount-check.json','rear.png'):
 upload(t/name,R/'0001/QA'/name)
for name in ('rgb_720p.mp4','rear_comparison.mp4'):
 upload(t/name,M/'Cal'/B/'0001'/name)
for name in ('mast.py','detail.py','planned.json','mounts.json','worker.sha256','rear.py','rear_data.py','support_check.py'):
 upload(A/name,R/'QA'/name)
add(R/'stands.json','{"0001":"346"}\n')
add(R/'QA/case-0001.json',json.dumps(dict(**v,accepted=True,seed=get(A/'planned.json')['0001']['seed'],review='已核对第 0、150、450、899 帧。涂装和标线可见，转弯入位，鼻轮对准第 2 条停位线。支架位于后方，横臂未遮挡扫描，立杆及顶盖每帧共 414 个有效点。相机壳侧后方近距离遮挡已保留。',scope='isolated pilot'),ensure_ascii=False,indent=2))
add(R/'manifest.csv','id,stand,model,frames,accepted\n0001,346,B757-200F,900,true\n')
add(R/'index.html',f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>346 机位 · 新支架试验</title><style>body{{max-width:1020px;margin:3em auto;padding:0 18px;background:#edf3f5;color:#153040;font:17px/1.7 system-ui}}a{{color:#006661}}img,video{{width:100%;border-radius:10px;background:#071620}}section{{display:grid;grid-template-columns:1fr 1fr;gap:1rem}}@media(max-width:700px){{section{{display:block}}}}</style>
<a href="../../index.html">鄂州花湖机场</a>　/　346 机位　/　B757-200F　/　0001
<h1>低位横臂与后移立杆试验</h1>
<p>沿用 ZHEC1200 第 0001 组的传感器位姿和 900 帧轨迹。立杆后移 54 厘米，横臂中心降至测距原点下方 37 厘米。传感器外壳按简化尺寸建模。独立试验已通过，未计入训练批次。</p>
<section><div><h2>摄像头</h2><video controls preload="none" poster="0001/rgb.png" src="../../Cal/{B}/0001/rgb_720p.mp4"></video><a href="../../Cal/{B}/0001/rgb.mp4">4096 × 3000 原始分辨率视频</a></div>
<div><h2>前向纯点云</h2><video controls preload="none" poster="0001/lidar.png" src="../../Cal/{B}/0001/lidar.mp4"></video><a href="0001/OT128.pcap">整圈 PCAP</a></div></section>
<h2>雷达后方变化</h2><video controls preload="none" poster="0001/QA/rear.png" src="../../Cal/{B}/0001/rear_comparison.mp4"></video>
<p>前向点云视频与原版相同。后方两米内每帧新增 414 个立杆及顶盖回波。相机外壳在侧后方遮住 237 条射线，距离在仿真测距下限以内，记录为零。</p>
<section><div><h2>支架外观</h2><a href="0001/QA/support.png"><img src="0001/QA/support.png"></a><p>外观图显示扫描窗口。测距模型保留光学通道，不将窗口作为不透明障碍物。</p></div><div><h2>双路抽帧</h2><a href="0001/QA/stages.jpg"><img src="0001/QA/stages.jpg"></a></div></section>
<a href="0001/QA/mount-check.json">支架检查</a>　<a href="0001/verified.json">验收结果</a>　<a href="0001/QA/checks.json">点云核验</a>　<a href="../../GT/{B}/0001/gt.json">逐帧真值</a>　<a href="../../GT/{B}/0001/lines.csv">停位线</a>　<a href="files.sha256">文件校验</a></html>''')
for name,h in checks.items():
 assert s.sha(Path(name))==h,name
print('verified',len(checks),flush=True)
s.close()
data=''.join(f'{h}  {name}\n' for name,h in sorted(checks.items()))
if not (R/'files.sha256').exists():write(R/'files.sha256',data)
assert (R/'files.sha256').read_text()==data
