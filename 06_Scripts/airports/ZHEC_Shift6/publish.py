from delivery import *
guard(M)
R=M/'Reg'/B
t=Path(ram)
s=Share()
checks=get(R/'QA/ingest-0001.json')
v=get(R/'0001/verified.json')
assert v["matched"]==v["rays"]>=384 and v['frames']==900
def upload(f,p):
 dst=p.relative_to(M)
 h=digest(f)
 put_file(M,dst,f,h,s)
 checks[str(dst)]=h
def add(p,data):
 if not p.exists():write(p,data)
 assert p.read_text()==data
 checks[str(p.relative_to(M))]=digest(p)
mc=get(t/'mount-check.json')
assert mc['unchanged_aircraft_poses']==900
for name in ('stand.png','mount-check.json','compare.png','site.log'):
 upload(t/name,R/'0001/QA'/name)
for name in ('rgb_720p.mp4','compare.mp4'):
 upload(t/name,M/'Cal'/B/'0001'/name)
for name in ('mast.py','detail.py','side.py','planned.json','mounts.json','worker.sha256','prepare.py','support_check.py','preview.sh','site_check.py'):
 upload(A/name,R/'QA'/name)
add(R/'stands.json','{"0001":"346"}\n')
add(R/'QA/case-0001.json',json.dumps(dict(**v,accepted=True,seed=get(A/'planned.json')['0001']['seed'],review=(t/'review.txt').read_text(),scope='isolated pilot, 6 m back from ZHEC_MastPilot_20261228'),ensure_ascii=False,indent=2))
add(R/'manifest.csv','id,stand,model,frames,accepted\n0001,346,B757-200F,900,true\n')
add(R/'index.html',f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>346 机位 · 设备后移 6 米</title><style>body{{max-width:1090px;margin:2em auto;padding:0 18px;background:#eef3f5;color:#153040;font:17px/1.7 system-ui}}a{{color:#006661}}img,video{{width:100%;border-radius:10px;background:#071620}}section{{display:grid;grid-template-columns:1fr 1fr;gap:1rem}}@media(max-width:700px){{section{{display:block}}}}</style>
<a href="../../index.html">鄂州花湖机场</a>　/　346 机位　/　B757-200F　/　0001
<h1>设备后移 6 米的视野对比</h1>
<p>以第一条停位线和中心线的交点为参照，雷达的水平距离由 9.74 米变为 15.74 米。摄像头、雷达和立杆整体移动，离地高度和朝向不变。左右两侧使用同一架飞机和相同的 900 帧轨迹。</p>
<video controls preload="metadata" poster="0001/QA/compare.png" src="../../Cal/{B}/0001/compare.mp4"></video>
<p>左侧为<a href="../ZHEC_MastPilot_20261228/index.html">原位置</a>，右侧为后移后。上排是摄像头，下排是同一时刻的点云。</p>
<section><div><h2>后移后的摄像头</h2><video controls preload="none" poster="0001/rgb.png" src="../../Cal/{B}/0001/rgb_720p.mp4"></video><a href="../../Cal/{B}/0001/rgb.mp4">4096 × 3000 原片</a></div>
<div><h2>后移后的纯点云</h2><video controls preload="none" poster="0001/lidar.png" src="../../Cal/{B}/0001/lidar.mp4"></video><a href="0001/OT128.pcap">整圈 PCAP</a></div></section>
<h2>停稳时的相对位置</h2><a href="0001/QA/stand.png"><img src="0001/QA/stand.png"></a>
<p>立杆位于首条停位线前方 16.94 米。设备外壳是简化模型，侧视图显示扫描窗口。此次为独立试验，未计入训练批次。</p>
<a href="0001/QA/stages.jpg">抽帧</a>　<a href="0001/QA/mount-check.json">安装检查</a>　<a href="0001/verified.json">验收结果</a>　<a href="0001/QA/checks.json">点云核验</a>　<a href="../../GT/{B}/0001/gt.json">逐帧真值</a>　<a href="../../GT/{B}/0001/lines.csv">停位线</a>　<a href="files.sha256">文件校验</a></html>''')
for name,h in checks.items():
 assert s.sha(Path(name))==h,name
print('verified',len(checks),flush=True)
s.close()
data=''.join(f'{h}  {name}\n' for name,h in sorted(checks.items()))
if not (R/'files.sha256').exists():write(R/'files.sha256',data)
assert (R/'files.sha256').read_text()==data
