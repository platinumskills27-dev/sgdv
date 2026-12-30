from report import *
import math
def errors(a):
 est=a['T_stand_from_lidar'];ref=sensor['T_stand_from_lidar']
 delta=[est[j][3]-ref[j][3] for j in range(3)]
 angle=math.degrees(math.acos(min(1,max(-1,(sum(est[j][k]*ref[j][k] for j in range(3) for k in range(3))-1)/2))))
 return [round(z,6) for z in [*delta,math.hypot(*delta),angle]]
def landing(R,bounds):
 for ext in ['md','html']:
  path=R/('index.'+ext)
  original=path.read_text() if path.exists() else ('# ZHEC · 鄂州花湖机场\n\n' if ext=='md' else '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>ZHEC · 鄂州花湖机场</title><style>body{margin:8%;font:18px/2 system-ui;color:#183648}a{color:#07665b}</style><h1>ZHEC · 鄂州花湖机场</h1></html>')
  if B in original:continue
  ref='Reg/'+B+'/index.html'
  title=f'346 机位 · B757-200F · {bounds} · 三路视频、点云、标定与真值'
  if ext=='md':page=original.rstrip()+f'\n- [{title}]({ref})\n'
  else:
   assert '</html>' in original
   page=original.replace('</html>',f'<a class="item" href="{ref}">{title}</a></html>')
  write(path,page)
def publish(R,records,plan):
 reg=R/'Reg'/B;gt=R/'GT'/B;bounds='001–050' if R==D else '051–250'
 ids=list(records);aligned=[i for i in ids if 'mapped' in records[i]]
 if not ids:return
 lines=io.StringIO();w=csv.DictWriter(lines,fieldnames=['id','airport','stand','role','model','seed','route','frames','points','rays','drift_m','mapped','receipts'])
 w.writeheader();w.writerows(records.values())
 write(reg/'inventory.csv','\ufeff'+lines.getvalue())
 write(reg/'cases.json',list(records.values()))
 write(reg/'stands.json',{i:'346' for i in ids})
 n=sum(v['receipts'] for v in records.values())
 write(reg/'status.json',dict(batch=B,updated=now(),volume=bounds,generated=len(ids),target=len(plan),alignment=len(aligned),feishu=n))
 overview=f'本卷 {bounds} 共计划 {len(plan)} 组，生成验收通过 {len(ids)} 组，对齐视频已发 {len(aligned)} 组，飞书视频回执共 {n} 条。'
 readme=f"""# 鄂州花湖机场 ZHEC · 346 机位 · {B}

{overview}

001–050 在本机 /dev/sdb3 挂载点下的 VDGS/ZHEC，051–250 在 ~/MQ/VDGS/ZHEC。每卷独立建索引。清单按验收进度更新。

- Cal/{B}/编号/ 下的 rgb.mp4 为原畸变 4096×3000 摄像头画面。lidar.mp4 为纯点云回放，alignment.mp4 为第三人称点云与像素对齐视频，后两者为 1280×720。均为 90 秒、每秒 10 帧。每组发送对齐视频，每满十组另发末组的 RGB 等比例 720 高度预览及雷达视频。
- Reg/{B}/编号/ 存放 OT128.pcap、角度表 angles.csv、发射表 fire.csv、相机参数 camera.json、验收 verified.json 和 QA/。每个 PCAP 为 810000 个数据包，10 Hz 单回波，遮挡用完整场景网格计算。每个场景抽检四个时刻的 384 条射线。机坪、停位线、交通和纹理依据现有 ZHEC 模型。RGB 采用 Cycles 静态场景和深度、逐帧动态飞机网格及深度遮挡，最后施加镜头畸变。仿真不代表现场实测。
- 同组 Alignment/ 内的 extrinsics.json 是独立估计的传感器到机位的位姿。标定使用原始视频、点云、两设备间的固定变换与机位库，不读取生成真值。地面拟合和图像识别以首条停位线为原点，+X 沿机位向外，+Z 向上。frames.csv 的 pair_offset 为 mapping.u32 中的记录偏移，每条为两个小端 uint32。射线编号为每圈包序号 × 256 + 块号 × 128 + 通道，像素编号为 v × 4096 + u，均从 0 开始。逐帧按同一圈投影并保留同像素最近深度。相机与雷达间变换已知，像素着色效果本身不能证明设备到机位的位姿精度。verified.json 给出有效点数和哈希，receipt.json 为视频发送回执。
- GT/{B}/handoff.json 为本批固定输入。原文件标记为待复核估计，仅用作本批仿真基准。雷达离地 5.18554 m，摄像头 5.24537 m。每组 gt.json 含逐帧航向、鼻轮及其他真值，lines.csv 含机位线和全部停位线。飞机沿两条进场路径变速转弯、修正横向偏移，在第二条停位线停稳。全批使用 346 机位现有 B757-200F 模型和不同随机种子。
- Reg/{B}/QA/ 下保存本卷预锁定计划、逐组落盘校验和十组抽样发送回执。inventory.csv 和 cases.json 仅列出已验收组，stands.json 仅保存编号与机位号的映射。整卷完成后 files.sha256 中路径相对本卷 ZHEC 根目录。
"""
 write(reg/'README.md',readme)
 content=['''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ZHEC · 346 机位</title><style>body{font:16px/1.7 system-ui;max-width:1180px;margin:3em auto;padding:0 24px;color:#173346;background:#f3f7f8}table{border-collapse:collapse;width:100%;background:white}th,td{padding:8px;border-bottom:1px solid #d9e3e6;white-space:nowrap;text-align:left}a{color:#006b61;text-underline-offset:4px;margin-right:12px}th{background:#173346;color:white}tr:hover{background:#e0f1eb}div{overflow:auto}small{letter-spacing:1px}</style>''',f'<small>{B} · B757-200F</small><h1>鄂州花湖机场 · 346 机位</h1><p>{overview}</p><p><a href="README.md">数据说明</a><a href="inventory.csv">清单</a><a href="stands.json">机位</a><a href="../../GT/{B}/handoff.json">固定外参</a></p><div><table><tr><th>编号</th><th>90 秒视频</th><th>传感器</th><th>独立估计与映射</th><th>真值</th><th>核验</th></tr>']
 for i in ids:
  c=f'../../Cal/{B}/{i}';g=f'../../GT/{B}/{i}';a=i+'/Alignment'
  def link(p,t):return f'<a href="{p}">{t}</a>'
  video=link(c+'/rgb.mp4','RGB')+link(c+'/lidar.mp4','点云')
  extr='处理中'
  if i in aligned:
   video+=link(c+'/alignment.mp4','对齐')
   extr=link(a+'/extrinsics.json','外参')+link(a+'/frames.csv','帧表')+link(a+'/mapping.u32','映射')
  cols=[i,video,link(i+'/OT128.pcap','PCAP')+link(i+'/camera.json','参数'),extr,link(g+'/gt.json','GT')+link(g+'/lines.csv','标线'),link(i+'/verified.json','验收')+link(i+'/QA/stages.jpg','预览')]
  content.append('<tr>'+''.join('<td>'+v+'</td>' for v in cols)+'</tr>')
 write(reg/'index.html',''.join(content)+'</table></div></html>')
 landing(R,bounds)
 print(now(),bounds,overview,flush=True)
def collect(R,i,spec):
 path=R/'Reg'/B/i
 q=path.parent/'QA'
 if not (path/'READY.json').exists():return
 assert get(path/'READY.json')['approved']
 v=get(path/'verified.json')
 assert v['rays']==v['matched']==384 and v['frames']==900 and v['model']==spec['model'] and v['id']==i and v['stand']==spec['stand']=='346'
 d=dict(id=i,airport='ZHEC',stand='346',role='cargo',model=v['model'],seed=spec['seed'],route=spec['route'],frames=900,points=v['points'],rays=384,drift_m=v['drift_m'],receipts=0)
 refs=[]
 if int(i)%10==0:
  for name in ('rgb','lidar'):
   p=q/f'feishu-{i}-{name}.json'
   if p.exists():refs.append(check(get(p)))
 a=path/'Alignment'
 if (a/'receipt.json').exists():
  refs.append(check(get(a/'receipt.json')))
  e=get(a/'extrinsics.json');z=get(a/'verified.json')
  assert e['group']==z['id']==i and e['stand']=='346' and z['frames']==900 and z['min_mapped']>0 and z['duration_s']==90
  assert (a/'mapping.u32').stat().st_size==z['rgb_mapped']*8 and (R/'Cal'/B/i/'alignment.mp4').stat().st_size>0
  d['mapped']=z['rgb_mapped']
 d['receipts']=len(refs)
 return d,refs
def main():
 lock=open(A/'.index.lock','a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 mids=set()
 for R in [D,M]:
  guard(R)
  plan=get(R/'Reg'/B/'QA/locked.json')
  rows={};sent={};snap=None
  while True:
   for i,spec in plan.items():
    if i in sent and len(sent[i])==1+2*(int(i)%10==0):continue
    result=collect(R,i,spec)
    if not result:break
    row,refs=result
    for mid in set(refs)-set(sent.get(i,[])):
     assert mid not in mids
     mids.add(mid)
    rows[i]=row;sent[i]=refs
   n=len(rows);nr=sum(len(u) for u in sent.values())
   done=n==len(plan) and nr==n*6//5
   if n and snap!=(n,nr) and (n==1 or n%10==0 or done or not snap or nr//12>snap[1]//12):
    guard(R);publish(R,rows,plan);snap=n,nr
   if done:break
   time.sleep(25)
 assert len(mids)==300
 print(now(),'All 300 message ids verified')
if __name__=='__main__':main()
