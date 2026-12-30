from review_test import *
from html import escape
from html.parser import HTMLParser
import posixpath
G=M/'Reg'/B
def refs(i):
 return {'rgb':f'../../Cal/{B}/{i}/rgb_720p.mp4','lidar':f'../../Cal/{B}/{i}/lidar.mp4','原片':f'../../Cal/{B}/{i}/rgb.mp4','PCAP':f'{i}/OT128.pcap','GT':f'../../GT/{B}/{i}/gt.json','线表':f'../../GT/{B}/{i}/lines.csv','CONFIG':f'../../CONFIG/{B}/{i}/config.json','标定':f'{i}/camera.json','对照图':f'{i}/QA/stages.jpg','验收':f'QA/review-{i}.json'}
def website(cases):
 rows=[];options=[]
 for i,r in cases.items():
  options.append(f'<option value="{i}">{i}　{r["model"]}　/　{r["stand"]}</option>')
  entries=[]
  for k,path in refs(i).items():
   label={'rgb':'RGB 720p','lidar':'点云视频'}.get(k,k)
   entries.append(f'<a href="{path}" data-video="{k}">{label}</a>')
  cols=[f'<button data-id="{i}">{i}</button>',r['model'],r['stand'],f"{r['mount_y_m']:+.3f}",f"{r['height_m']:.3f}",f"{r['drift_m']:.3f}",f"第 {r['bar']} 条 / 共 {r['line_count']} 条",''.join(entries)]
  rows.append(f'<tr id="r{i}">'+''.join('<td>'+c+'</td>' for c in cols)+'</tr>')
 return (A/'overview.html').read_text().replace('__B__',B).replace('__OPTIONS__',''.join(options)).replace('__ROWS__','\n'.join(rows)).replace('__DATA__',json.dumps(cases,ensure_ascii=False).replace('</','<\\/'))
def csv_report(cases):
 buf=io.StringIO();w=csv.writer(buf)
 w.writerow(['数据用途','批次','编号','机位','机型','客货','种子','立杆横移_m','雷达高度_m','直线段最大漂移_m','目标停位线','停位线条数','视频帧数','PCAP包数','有效回波','抽验射线数','复核结果',*refs('')])
 for i,r in cases.items():
  w.writerow(['TEST',B,i,r['stand'],r['model'],r['role'],r['seed'],r['mount_y_m'],r['height_m'],r['drift_m'],r['bar'],r['line_count'],r['frames'],r['packets'],r['points'],r['rays'],'通过',*refs(i).values()])
 return buf.getvalue().encode('utf-8-sig')
def describe(cases,summary):
 return f"""# 测试数据 · 鄂州花湖机场 ZHEC · {B}

[双路回放及各组文件](index.html)　[清单](inventory.csv)　[验收汇总](QA/complete.json)　[机位映射](stands.json)

此批用于检查 3 号货机坪无廊桥机位的仿真效果。0001–0010 共 10 组，机型各不相同，9 架客机、1 架货机。使用 ZHEC_Lateral_20261228 计划的前十组和原种子 261225001–261225010。请避免与同源数据分配到不同的训练集和评测集。

## 文件位置

各路径从 MQ/VDGS/ZHEC 起算，将编号替换为四位数。

| 路径 | 文件内容 |
|---|---|
| Cal/{B}/编号 | rgb.mp4 为 4096 × 3000 RGB 原片，rgb_720p.mp4 是按比例缩放、左右补黑的预览。lidar.mp4 为 1280 × 720 纯点云视频 |
| Reg/{B}/编号 | OT128.pcap、角度表 angles.csv、发射时间表 fire.csv、相机参数 camera.json、验收记录与 QA 对照图 |
| GT/{B}/编号 | gt.json 含机型、安装和每帧鼻轮、航向、运动信息。lines.csv 为雷达系中心线和各停位线 |
| CONFIG/{B}/编号 | config.json 包含机位、中心线、停位线条数、各线编号、机型、端点和唯一目标标记 |

## 采集与验收

- 每组 90 秒，10 Hz，帧号 0–899，最后 40 帧停稳。双路视频解码并检查每帧显示时间，抽看第 0、150、450、899 帧。原片的标定不直接用于 720p 预览。
- 雷达为基准坐标系，平移单位为米。T_camera_from_lidar 表示从雷达到相机。每个机位固定一次安装，立杆横向偏移面向飞机左正右负，低位横臂前伸 1.2 米。具体位置见 [安装表](../../GT/{B}/offsets.csv)。轨迹横向漂移统计仅计入直线进位段。
- OT128 单回波，128 线，600 rpm，0.2°，逐通道时序。保留完整场景遮挡、微振及材质相关噪声。校正表为通用表，回波强度和测距噪声为模拟值。每组包含 810,000 包，712,800,024 字节。
- 共检查 {summary['rays']:,} 条场景射线。按 0.15 米阈值核验，透明贴图和边缘另行复核。核对每组立杆基座 5 个接地采样点、横臂、立杆回波和机体运动净空。以机位地平面检验鼻轮和目标停位线重合。
- 每组 QA/stages.jpg 左列为相机，右列为点云。批次 QA 内保存计划锁定、回读、视频解码和逐组检查记录。SHA-256 从机场目录执行 `sha256sum -c Reg/{B}/files.sha256`。校验清单自身除外。
"""
class Links(HTMLParser):
 def __init__(self):
  super().__init__();self.paths=[]
 def handle_starttag(self,tag,attrs):
  if tag=='a':self.paths.append(dict(attrs)['href'])
def check_links():
 links=Links();links.feed((G/'index.html').read_text())
 assert len(links.paths)==107
 for path in links.paths:
  full=Network(posixpath.normpath(str(G/path)))
  assert M in full.parents and B in full.parts and full.is_file() and full.stat().st_size>0,path
 print('verified',len(links.paths),'links')
def collect():
 guard(M)
 cases={};hashes={};sizes=[];video_bytes=0
 plan=get(Q/'locked.json')
 assert len(plan)==10 and plan==get(A/'planned.json')
 assert digest(Q/'locked.json')==(Q/'lock.sha256').read_text().split()[0]
 assert digest(M/'GT'/B/'mounts.json')==(Q/'lock.sha256').read_text().split()[2]
 assert get(Q/'pilot-approved')['id']=='0002' and get(Q/'cargo-approved')['id']=='0001'
 for i in plan:
  r=get(Q/f'review-{i}.json')
  assert r['status']=='accepted' and all(r[k]==v for k,v in evaluate(i).items())
  filemap=get(Q/f'ingest-{i}.json')|get(Q/f'video-{i}.json')['preview']
  check=get(Q/f'readback-{i}.json')
  assert check['result']=='SHA256 OK' and check['files']==len(filemap) and check['manifest_sha256']==hashlib.sha256(json.dumps(filemap,sort_keys=True).encode()).hexdigest()
  assert not hashes.keys()&filemap.keys()
  hashes.update(filemap)
  cases[i]=r
  sizes.append(check['bytes']);video_bytes+=check['video_bytes']
  assert (G/i/'OT128.pcap').stat().st_size==712800024
 assert len({r['model'] for r in cases.values()})==10 and len({r['stand'] for r in cases.values()})==8
 assert sum(r['role']=='freighter' for r in cases.values())==1
 for cat in ('Cal','GT','CONFIG','Reg'):
  assert sorted(p.name for p in (M/cat/B).iterdir() if p.name.isdecimal())==sorted(plan)
 summary=dict(airport='ZHEC',batch=B,dataset_split='TEST',source_plan='ZHEC_Lateral_20261228',total=len(plan),accepted=len(cases),state='finished',passengers=9,freighters=1,models=10,stands=8,case_files=len(hashes),case_bytes=sum(sizes),video_bytes=video_bytes,pcap_bytes=712800024*len(cases),pcap_packets=sum(r['packets'] for r in cases.values()),returns=sum(r['points'] for r in cases.values()),rays=sum(r['rays'] for r in cases.values()),rechecked=sum(r['rechecked'] for r in cases.values()),matched=sum(r['matched'] for r in cases.values()),frames_per_video=900,seconds_per_video=90,sha256_readback='passed',updated=now())
 return cases,summary,hashes
def publish():
 cases,summary,hashes=collect()
 assert not (G/'files.sha256').exists()
 for cat,label in [('Cal','摄像头原片、720p 预览和纯点云回放'),('Reg','OT128 PCAP、标定和验收记录'),('GT','逐帧真值、机位线与停位线、安装位置'),('CONFIG','每组独立的机位与停位线配置')]:
  write(M/cat/B/'TEST.md',f"# 测试数据 · {B}\n\n{label}。ZHEC 3 号货机坪，0001–0010 共 10 组，均已验收。与 1200 组计划的前十组使用相同机位、轨迹和种子，划分训练集和测试集时请避免重复。\n\n[双路回放及文件清单](../../Reg/{B}/index.html)\n")
 write(G/'cases.json',cases)
 write(G/'stands.json',{i:r['stand'] for i,r in cases.items()})
 write(G/'inventory.csv',csv_report(cases))
 write(G/'README.md',describe(cases,summary))
 write(G/'index.html',website(cases))
 write(Q/'complete.json',summary)
 write(Q/'progress.json',summary)
 for cat in ('Cal','GT','CONFIG','Reg'):
  for p in (M/cat/B).rglob('*'):
   if p.is_file() and str(p.rel()) not in hashes:
    assert not p.name.startswith('.'),p
    hashes[str(p.rel())]=digest(p)
 write(G/'files.sha256',''.join(f'{h}  {k}\n' for k,h in sorted(hashes.items())))
 assert {x[66:]:x[:64] for x in (G/'files.sha256').read_text().splitlines()}==hashes
 check_links()
 print(summary, 'total verified files', len(hashes))
def indexes():
 guard(M)
 assert get(Q/'complete.json')['accepted']==10 and (G/'files.sha256').is_file()
 label='【测试数据】ZHEC · 3 号货机坪 · 10 组靠泊 · 10 种机型 · 2026-12-28'
 for base,prefix,marker in [(Path(M),'','</html>'),(Path(M).parent,'ZHEC/','</main>')]:
  link=prefix+'Reg/'+B+'/index.html'
  assert (base/link).is_file()
  for suffix in ('md','html'):
   fp=base/('index.'+suffix);old=fp.read_text()
   if link in old:continue
   if suffix=='md':new=old.rstrip()+'\n- ['+label+']('+link+')\n'
   else:
    assert old.count(marker)==1
    new=old.replace(marker,'<a class="batch" href="'+link+'">'+label+'</a>'+marker)
   temp=fp.with_name('.test10-'+uuid.uuid4().hex+'.part')
   with temp.open('x') as f:
    f.write(new);f.flush();os.fsync(f.fileno())
   assert fp.read_text()==old and temp.read_text()==new
   os.replace(temp,fp)
   assert fp.read_text()==new
   print('linked',fp)
if __name__=='__main__':
 if sys.argv[1:]==['publish']:publish()
 elif sys.argv[1:]==['indexes']:indexes()
 elif sys.argv[1:]==['check']:check_links()
 else:raise SystemExit('publish | check | indexes')
