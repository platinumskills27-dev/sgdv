from pathlib import Path
import csv,json,os,struct,hashlib
from collections import Counter
root=Path.cwd()
suffix=os.getenv('SIGNS_SUFFIX','')
qa=root/'07_QA'/('signs'+suffix)
im=root/'08_Exports'/('Signs'+suffix)
model=root/'05_Models'/('Signs'+suffix)
run='./06_Scripts/signs'+suffix+'/run.sh'
def load(n):return json.loads((qa/(n+'.json')).read_text(encoding='utf8'))
def read(n):
 with (qa/(n+'.csv')).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def dump(n,rows):
 with (qa/(n+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
def check(name):
 s=(qa/(name+'.sha256')).read_text()
 for line in s.splitlines():
  h,p=line.split('  ',1)
  assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==h
 return s
src=check('source');out=check('output')
st=load('state_after');assert st==load('state_before')
T=load('plan');A=read('groups');N=read('neighbors');V=load('verification');P=read('after_samples')
assert not V['issues']
n=Counter(r['操作'] for r in A);k=Counter(r['类别'] for r in A)
down=[r for r in A if '下降' in r['操作']];up=[r for r in A if '抬升' in r['操作']]
brief=Counter((r['对象'],r['类别']) for r in down)
near=Counter(r['分类'] for r in N)
log=qa/'structure_before.log'
if not log.exists():log=qa/'structure.log'
wall=[]
for line in log.read_text().splitlines():
 if line.startswith('attach '):
  _,obj,index,x,y,z,w,d,h,g=line.split()
  wall.append(dict(对象=obj,首顶点=index,X=x,Y=y,Z=z,宽=w,深=d,高=h,到建筑最小距离=g,操作='保留'))
dump('wall_signs',wall)
reviews=[];deep=[];imgref='../../08_Exports/'+im.name
for a in N:
 if not a['采样'] or not int(a['采样']):continue
 f=a['物体'];z=float(a['最小净空'] or 0);g=float(a['最大净空'] or 0)
 if not int(a['无面']) and z>=-.01 and g<=.01:continue
 why='地面缺失，保留原位' if int(a['无面']) else '廊桥深埋构件，保留原安装关系' if a['分类']=='07' else '轮组与平台重叠，部分仍在原路面' if z<-.03 else '轮底浅嵌，保留'
 if a['分类'] in ['12','13'] and z<-.03:deep.append(a)
 reviews.append({**a,'复查结论':why})
if reviews:dump('neighbor_review',reviews)
captures=[]
for f in sorted(im.rglob('*.png')):
 data=f.read_bytes();assert data.startswith(b'\x89PNG') and data[-8:-4]==b'IEND'
 w,h=struct.unpack('>II',data[16:24]);assert (w,h)==((1440,1080) if f.parent==im else (640,480))
 captures.append(dict(图像=str(f.relative_to(im)),宽=w,高=h,SHA256=hashlib.sha256(data).hexdigest()))
dump('renders',captures)
assert len(list(im.glob('*.png')))==5
def mx(r,field):return max(float(a[field]) for a in r if a[field])
def mn(r,field):return min(float(a[field]) for a in r if a[field])
def label(a):return f"{a['组']} ({float(a['X']):.2f}, {float(a['Y']):.2f})"
def pic(name):return f"[修前]({imgref}/review/{name}_before.png) · [修后]({imgref}/review/{name}_after.png)"
md=f"""# PEK 机位牌、牌架与周边设备复验

本次在 {root} 使用 Blender {st['version']}，单位为 {st['units'][0]}，单位比例 {st['units'][1]}。坐标和 CSV 长度均为世界坐标米，净空为支点 Z 减支撑面 Z。

{'读取 Grounded 版。' if 'Grounded/' in src else '本机未找到 Grounded 文件对，使用 05_Models 原版。没有重做轮胎或全场车辆接地。'}源文件复算 SHA-256 一致。入口副本内容与原入口相同。仅保存副本底模，另起 Blender 后台进程从副本入口重新加载。

## 结果与例外

全场 {len(set(a['对象'] for a in A))} 个 JWH 网格，{len(A)} 组，包含牌面 {k['牌面']}、牌架 {k['牌架']}、设备箱 {k['设备箱']}。按实体统计，覆盖空机位。另有 {len(wall)} 个使用 JWH 材质的航站楼连通片，抽样到同楼其他表面的最近距离最大约 {1000*mx(wall,'到建筑最小距离'):.2f} mm，保留墙挂关系。

|处理|数量|说明|
|---|---:|---|
|补双柱支架|{n['补双柱']}|下横梁、立柱、脚板、各脚四颗螺栓和独立混凝土基础|
|保留灯杆挂装|{n['原灯杆挂装']}|{', '.join(k+' 与 '+v['mount'] for k,v in T.items() if 'mount' in v)}，三角面相交|
|整组下降|{len(down)}|{'，'.join(f'{o} {a} {c}' for (o,a),c in sorted(brief.items()))}，含 {n['下降并补坡垫']} 处坡垫|
|抬到平台|{len(up)}|抬升约 {1000*mx(up,'位移Z') if up else 0:.2f} mm|
|保留已有接地组|{n['保留']}|保留轻微埋深|

**明确接地 {sum(r['状态']=='接地' for r in A)} 组。** {V['points']:,} 个有效支撑采样中最大正间隙 {1000*mx(P,'净空'):.4f} mm。分布包含逐脚地面、原底座对坡垫及坡垫对地面。除坡垫底外，最大嵌入 {-1000*mn([p for p in P if p['支点']!='坡垫底'],'净空'):.3f} mm。{V['joints']:,} 项新支架连接抽测的最大距离 {1000*V['jointmax']:.4f} mm。原顶点最大水平变化 {V['maxxy']} m，Z 位移与计划最大偏差 {V['maxerr']*1000:.6f} mm。

### 跨坡基础

|组与中心 XY|修前高差 mm|升降 m|垫座底最大埋深 mm|
|---|---:|---:|---:|
"""
for a in down:
 if '坡垫' in a['操作']:md+=f"|{label(a)}|{(float(a['原最大净空'])-float(a['原最小净空']))*1000:.2f}|{float(a['位移Z']):.5f}|{-float(a['新最小净空'])*1000:.2f}|\n"
md+=f"""
垫座按实际底座朝向外扩，按 31 × 41 点扫描取平台最高点以上 18 mm 设水平顶面，底部埋至最低点下 12 mm。复验底座各角、中点和中心到垫顶，单列垫底埋入量。未修改坡面。

### 缺少可信支撑面

{sum(t['check'] for t in T.values())} 块牌面下只有 Backdrop terrain 可见。保留牌面原位，柱基按可见表面下延约 0.23 m 作仿真埋设。没有把背景计入有效支撑面，真实基础标高待核。以下位置另含灯组缺失路面采样点，灯组未移动。修前和修后图按坐标配对，个别从背面看编号为镜像。

|实体|X|Y|复核图|
|---|---:|---:|---|
"""
for name,(pos,u) in load('review').items():md+=f'|{name}|{pos[0]:.3f}|{pos[1]:.3f}|{pic(name)}|\n'
md+=f"""
## 周边 15 米

按每组中心至物体水平包围盒最近距离并集去重，先用变换后的包围盒，再用求值顶点收紧范围。共 {len(N)} 个候选对象，包括地勤设备 {near['12']}、车辆 {near['13']}、灯组 {near['14']}、廊桥 {near['07']}、建筑及其他 {len(N)-sum(near[i] for i in ['12','13','14','07'])}。历史数 316 采用不同场景或筛选口径，本次计入建筑等大网格初筛项，连通件筛查详见 structures.csv，不能据差额推断新增物体。

低位连通部件、轮底或支脚共采样 {sum(int(a['采样']) for a in N):,} 点，其中 {sum(int(a['无面']) for a in N):,} 点未命中有效面。有效点最大正间隙 {1000*mx(N,'最大净空'):.3f} mm。重开复测与原表一致。未找到可确认整组悬空且有可靠落点的邻近独立实体。灯组的缺面点没有通过验收，尤其应核对完全缺面的灯组。其他大建筑及连接构件仅按连通性和位置排查，未逐片验证承重。

对嵌入超过 10 mm 和缺面项逐件列入 neighbor_review.csv。廊桥深埋构件保留，GS06/GS08 少量浅嵌保留。另有 {len(deep)} 台地勤车辆部分轮底进入 T3 平台，其他轮底在路面。按任务限定仅移动确认无支撑的周边独立物体，未调整这些车辆。

|物体|最深嵌入 mm|复查|
|---|---:|---|
"""
for a in deep:md+=f"""|{a['物体']}|{-1000*float(a['最小净空']):.2f}|[截图]({imgref}/review/{a['物体'].replace(' #','_')}_after.png)|\n"""
md+=f"""
## 测量与完整性

- 在依赖图求值网格上建立世界坐标 BVH，向下搜索近地 GE01–03、航站楼、通道、T3_Tunnel 等表面，排除牌体、标线、装饰与点云。按原拓扑边连通、1.6 m 网格八邻域与独立底座中心归组。核对所有目标顶点唯一、无跨组面、无修改器与共享编辑。修改时把世界 Z 位移转换到局部坐标。重开后重新分组，逐组核对索引。
- 牌面修前净空从计划支柱位置的牌底高度计算，修后以实际脚底计算。牌架和设备按各底部连通件取角点、边中点、中心。新增件以 SG_ 和组号命名，基础典型 0.44 × 0.48 m，灯杆旁缩至 0.285 m 见方。尺寸为仿真示意。检查了相邻灯杆等近物相交及新增柱基间重叠，未做完整行车轨迹、风荷载、地质或运行安全认证。
- {len(st['fleet'])} 架飞机的机位、原对象世界矩阵、{len(st['cameras'])} 台相机、{len(st['markers'])} 个时间轴标记、原网格拓扑与 UV、材质分配和 {st['packed']} 张打包图像计数一致。前后执行 bpy.ops.file.report_missing_files()，缺失清单为 {st['missing']}。原入口和新入口均使用 //PEK_332_Cycles.blend，新解析路径为 {next(iter(st['libs'].values()))}。
- 逐组数据在 [groups.csv](groups.csv)。mapping.json 保存原索引和世界坐标，plan.json 保存方案，built.json 保存新增构件索引。before_samples.csv、after_samples.csv 和 joints.csv 为逐点数据。neighbors.csv、neighbor_samples.csv 及对应 _after 文件为邻近复测。wall_signs.csv 为楼体挂装，renders.csv 为图像尺寸和哈希。

## Cycles 对照

|视角|修前|修后|
|---|---|---|
|554 背面与箱体|[修前]({imgref}/554_back_before.png)|[修后]({imgref}/554_back_after.png)|
|554 正面|—|[修后]({imgref}/554_front_after.png)|
|W108|[修前]({imgref}/W108_before.png)|[修后]({imgref}/W108_after.png)|

主图 1440 × 1080，复核图 640 × 480。相机临时启用，未写入工程。

## 启动与复现

从工程根目录执行。open 打开副本，check 新建复验记录，build 从源文件对另建版本。

~~~bash
{run} open {suffix}
{run} check {suffix}
{run} build
~~~

## SHA-256

~~~text
{src}{out}~~~
"""
(qa/'report.md').write_text(md,encoding='utf8')
