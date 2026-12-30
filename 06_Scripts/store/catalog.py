"""Generate offline, relative-path indexes of all published VDGS docking data."""
from pathlib import Path
import html,json,re,sys
from urllib.parse import quote
from pcap import guard,BASE
from layout import digest
from publish import put
esc=html.escape
def link(p,label,markdown=False):
 url=quote(str(p),safe='/_.-')
 if markdown:return f'[{label}]({url})'
 return f'<a href="{url}">{esc(label)}</a>'
def catalog(batches,available,base=BASE,write=True):
 def exists(path):return str(path) in available
 batches=dict(sorted(batches.items(),key=lambda x:('Pilot' in x[0],x[0]!='Fleet30',x[0])))
 total=sum(len(v) for v in batches.values())
 description=[
 ('Cal','靠泊视频','每组的 rgb.mp4 是相机画面，lidar.mp4 是由 PCAP 解码的纯点云回放。两路均为 1280 × 720、10 帧/秒、90 秒。'),
 ('Reg','雷达与验收','OT128.pcap 为全周激光雷达仿真数据。angles.csv、fire.csv 分别是角度与发射时序表。QA 收录射线、解码、净空和渲染记录。'),
 ('GT','Ground Truth','gt.json 记录传感器位姿、机型、鼻轮位置、航向角和标线。lines.csv 记录中心线及六条停位线。坐标单位为米。')]
 note='三个目录通过批次和编号对应。G518 单机试验直接用样本目录，线表名为 G518_lines.csv。盲测时只向算法提供授权输入，隔离 GT、含真值的合包和验收资料。'
 footer='OT128 数据为仿真结果。SDK 解码和几何检查不代表实机等效。旧工作区仍保留计算和复现所需的文件。'
 m=['# ZBAA · 北京首都机场 · VDGS 靠泊数据索引','',f'共享盘目录 `~/MQ/VDGS/ZBAA/`　｜　{len(batches)} 个批次与试验　｜　{total} 组　｜　{total*2} 段正式视频　｜　{total} 份 PCAP　｜　{total} 份逐帧真值','', '[打开可搜索的目录](index.html)','']
 m+=['[机位线审核图册](Reg/StandLibrary/stand_library.html) · [机位线库 JSON](Reg/StandLibrary/stand_library.json) · [文件校验](Reg/StandLibrary/SHA256SUMS) · [模板编辑](Reg/StandLibrary/editor.html) · [关键帧标注](Reg/StandLibrary/annotate.html) · [机位线数据包与俯视图](Reg/ZBAA_StandLibrary_v2.zip)','']
 cards=[]
 for i,(folder,title,desc) in enumerate(description,1):
  cards.append(f'<section><span class="num">0{i}</span><h2>{link(folder+"/",folder+"/")} <small>{title}</small></h2><p>{desc}</p></section>')
  m.extend([f'- [{folder}/]({folder}/)　**{title}**　{desc}'])
 m+=['',note,'','## 路径示例','','~~~text','Cal/Blind10B/01/rgb.mp4','Cal/Blind10B/01/lidar.mp4','Reg/Blind10B/01/OT128.pcap','Reg/Blind10B/01/QA/rays.csv','GT/Blind10B/01/gt.json','GT/Blind10B/01/lines.csv','~~~','','## 交付与校验','','- 每组 SHA256SUMS 对应两路视频、点云包、逐帧真值、线表和两张雷达参数表。批次的 files.sha256 还覆盖预览、回执及验收文件。','- 从共享盘 VDGS/ZBAA 目录运行 `sha256sum -c Reg/Blind10B/files.sha256` 可校验整批。替换批次名即可校验其他批次。','- 盲测批次的 stands.json 只有编号与机位的映射。Validation 存放独立测试的报告与证据，QA 存放仿真验收记录。','- video_names.csv 可查找飞书文件对应的正式视频。旧版及早期预览保存在 [Cal/Archive/](Cal/Archive/)，不计入正式样本。Rec 为原有空目录，不用于本次归档。','- Fleet30 的回放合包包含视频与真值，放在 GT/Fleet30/Archive。旧报告中的历史路径指向生成时的工作区，现行路径以本页为准。','',footer,'']
 rows=[];tabs=[f'<button data-batch="" aria-pressed="true">全部 <b>{total}</b></button>'];extras=[]
 for batch,cases in batches.items():
  if not re.fullmatch('[A-Za-z0-9_-]+',batch):raise ValueError(batch)
  title='G518 试验' if batch=='Pilot_A380_G518' else batch
  tabs.append(f'<button data-batch="{batch}" aria-pressed="false">{title} <b>{len(cases)}</b></button>')
  r='Reg/'+batch+'/';g='GT/'+batch+'/'
  opts=[(r+'files.sha256','批次校验'),(r+'stands.json','机位映射'),(r+'receipts.csv','飞书回执'),(r+'video_names.csv','视频名映射'),(r+'index.html','双路回放'),(r+'报告.md','试验说明'),(r+'summary.csv','验收汇总'),(r+'inventory.csv','样本清单'),(r+'Validation/'+batch+'-report.pdf','验证报告'),(r+'Validation/'+batch+'-evidence.zip','验证证据'),(g+'fleet.csv','机队真值表'),(g+'lines_all.csv','全部标线'),(g+'GroundTruth.zip','真值包'),(g+'Archive/Fleet30_Replay.zip','含真值回放包')]
  opts=[(p,l) for p,l in opts if exists(p)]
  extras.append(f'<div><strong>{title}</strong><span>'+''.join(link(p,l) for p,l in opts)+'</span></div>')
  m+=['## '+batch+f'　{len(cases)} 组','',' · '.join(link(p,l,True) for p,l in opts),'','|编号|机型|机位|视频|雷达|真值|验收|','|---|---|---|---|---|---|---|']
  for c in cases:
   k=c['id'];sub=batch+'/'+(k+'/' if k else '');reg='Reg/'+sub;gt='GT/'+sub;cal='Cal/'+sub
   model=esc(c['model']);stand=esc(c['stand']);label=k or '试验'
   a=[[(cal+'rgb.mp4','RGB'),(cal+'lidar.mp4','点云')],[(reg+'OT128.pcap','PCAP')],[(gt+'gt.json','逐帧'),(gt+c['linefile'],'标线')],[(reg+'QA/rays.csv','射线'),(reg+'SHA256SUMS','校验')]]
   for grp in a:
    for path,_ in grp:
     if not exists(path):raise FileNotFoundError(path)
   def group(t,md=False):return (' · ' if md else '').join(link(p,l,md) for p,l in t)
   m.append(f'|{label}|{model}|{stand}|'+ '|'.join(group(grp,True) for grp in a)+'|')
   rows.append(f'<tr data-batch="{batch}"><td>{title}</td><td>{label}</td><td>{model}</td><td><em>{stand}</em></td>'+''.join('<td>'+group(grp)+'</td>' for grp in a)+'</tr>')
  m+=['']
 template=Path(__file__).with_name('index.template').read_text()
 for k,v in dict(COUNT=total,VIDEOS=total*2,CARDS=''.join(cards),TABS=''.join(tabs),ROWS='\n'.join(rows),EXTRAS=''.join(extras),NOTE=note,FOOT=footer).items():template=template.replace('@@'+k+'@@',str(v))
 md='\n'.join(m)
 if write and (base/'index.html').exists() and (base/'index.md').exists():
  # Retain separately published ZBAA reviews and maps on direct catalogue rebuilds.
  before=(base/'index.md').read_text()
  page=(base/'index.html').read_text()
  additions=[line for line in before.splitlines() if line.startswith('[') and line not in md and '/files.sha256' not in line]
  insert='<p class="note">'
  notes=[line for line in page.splitlines() if line.startswith(insert) and '<a href=' in line and line not in template]
  md=md.replace('- [Cal/]', ''.join(line+'\n\n' for line in additions)+'- [Cal/]',1)
  template=template.replace(insert,''.join(line+'\n' for line in notes)+insert,1)
  for pattern,old,new in [(r'\]\(([^)]+)\)',before,md),(r'href="([^"]+)"',page,template)]:
   lost=set(re.findall(pattern,old))-set(re.findall(pattern,new))
   if lost:raise ValueError(f'旧链接将丢失，停止发布 {sorted(lost)[:5]}')
 for name,blob in [('index.md',md.encode()),('index.html',template.encode())]:
  if write:put(name,blob,digest(blob),True)
  else:(base/name).write_bytes(blob)
 print('Index',len(batches),total,flush=True)
if __name__=='__main__':
 guard();batches={};available=set()
 for metadata in sorted((BASE/'Reg').glob('*/cases.json')):
  batches[metadata.parent.name]=json.loads(metadata.read_text())
  manifest=metadata.with_name('files.sha256')
  available.add(str(manifest.relative_to(BASE)))
  for line in manifest.read_text().splitlines():
   h,p=line.split('  ',1)
   if not (BASE/p).is_file():raise FileNotFoundError(p)
   available.add(p)
 if not batches:raise RuntimeError('No published cases')
 catalog(batches,available)
