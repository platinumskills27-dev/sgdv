from pathlib import Path
import json,hashlib,os,subprocess as sp,sys,csv,io,shutil,tarfile,re
from share import Share
V=Path.home()/'mingqi_workspace/VDGS';A=Path(__file__).resolve().parent;R=Path.home()/'MQ/VDGS/ZHEC'
def batch_root():
 assert os.path.ismount(R.parents[1]) and R.resolve()==R and os.access(R,os.W_OK)
 return R
def digest(p):
 with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def get(p):return json.loads(p.read_bytes())
def store(p,data):
 if not isinstance(data,str):data=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
 tmp=p.with_name('.'+p.name+'.part');tmp.write_text(data);tmp.replace(p)
def receive(B):
 i='01';ram='/dev/shm/'+B;temp=Path(ram)/'staging';Q=R/'Reg'/B/'QA';spec=get(Q/'locked.json')[i]
 assert os.path.ismount(Path.home()/'MQ') and os.path.ismount('/dev/shm') and shutil.disk_usage('/dev/shm').free>1500000000
 for cat in ['Cal','Reg','GT']:(temp/cat).mkdir(exist_ok=True,parents=True)
 qa=temp/'Reg/QA';qa.mkdir(exist_ok=True)
 names=['gt.json','lines.csv','rgb.mp4','lidar.mp4','OT128.pcap','angles.csv','fire.csv','verified.json','rgb.png','lidar.png','SHA256SUMS']
 cmd=f'cd {ram} && test -f work/{i}/verified.json && tar cf - work/{i}/{{'+','.join(names)+'} '+f'{i}/*.log {i}/case {i}/scene.json {i}/secondary.json {i}/precision.json {i}/rays.csv'
 seen=set()
 with sp.Popen(['wellocean',cmd],stdout=sp.PIPE) as ps:
  with tarfile.open(fileobj=ps.stdout,mode='r|',bufsize=1024*1024) as tar:
   for item in tar:
    p=Path(item.name)
    assert item.isfile() and not p.is_absolute() and '..' not in p.parts and p.name not in seen
    seen.add(p.name)
    if p.parent==Path('work')/i:
     assert p.name in names
     folder='Cal' if p.suffix=='.mp4' else 'GT' if p.name in ('gt.json','lines.csv') else 'Reg'
     dest=temp/folder/p.name if p.name!='SHA256SUMS' else qa/'source.sha256'
    else:
     assert p.parent==Path(i) and (p.suffix=='.log' or p.name in ['rays.csv','case','secondary.json','precision.json','scene.json'])
     dest=qa/p.name
    with dest.open('wb') as out:shutil.copyfileobj(tar.extractfile(item),out,1024*1024)
    assert dest.stat().st_size==item.size
  ps.stdout.read()
  if ps.wait():raise IOError('tar stream error')
 assert set(names)<=seen
 truth=get(temp/'GT/gt.json');v=get(temp/'Reg/verified.json')
 assert v['id']==i and truth['seed']==spec['seed'] and truth['airport']=='ZHEC'
 assert all(truth[k]==v[k]==spec[k] for k in ('model','stand','source'))
 assert v['frames']==len(truth['frames'])==900 and len(truth['stop_lines'])==len(spec['layout']['stop_lines'])
 assert truth['frames'][-1]['stand_pose']==[0,0,0] and abs(v['mount_y_m'])<=4 and 0<v['drift_m']<=2
 assert (qa/'case').read_text().split()==[spec['stand'],'0']
 assert 'intersections Counter()' in (qa/'clear.log').read_text()
 assert (qa/'decode.log').read_text().splitlines()[-1]=='points '+str(v['points']) and v['points']>0
 assert (temp/'Reg/OT128.pcap').stat().st_size==712800024
 rays=list(csv.DictReader(open(qa/'rays.csv')))
 assert len(rays)==v['rays']==v['matched']>0 and {r['frame'] for r in rays}=={'0','150','450','899'}
 assert spec['role']==truth['role']
 if spec['role']=='cargo':
  mast=truth['mast']
  assert truth['support']=='mast' and mast['apron']==3 and mast['marking_face']==spec['face']
  assert mast['support_hit'][0]=='VDGS_Mast_arm' and len(mast['ground_hits'])==5
  assert all(o.startswith('Ramp') and abs(7-d)<.06 for o,d in mast['ground_hits'])
  assert all(any(pref in r['expected'] for r in rays) for pref in ('VDGS_Mast_',spec['source'],'mast.','Ramp'))
  assert truth['label_basis']==spec['layout']['stop_lines'][1]['aircraft'] and 'B757-200' in truth['label_basis']
 else:
  assert truth['role']=='passenger' and truth['support']=='terminal_wall'
  assert truth['wall_hit']==[truth['terminal'],0.5] and all(any(pref in r['expected'] for r in rays) for pref in ('Jetway','Stopboard',spec['source'],'mast.'))
 assert len(list(csv.reader(open(temp/'GT/lines.csv',encoding='utf-8-sig'))))==len(truth['stop_lines'])+2
 assert all(x['labels']==y['aircraft'] for x,y in zip(truth['stop_lines'],spec['layout']['stop_lines']))
 sp.run(['02_Tools/tour-env/bin/python',str(A/'audit_data.py'),str(temp)],check=True)
 scene=V/'05_Models/ZHEC'/(B+'_'+spec['stand']+'_'+spec['model']+'.blend')
 blender=next((V/'02_Tools').glob('blender-*/blender'))
 env=dict(os.environ,RUNROOT=ram,H=ram,ID=i,SAVE_SCENE=str(scene))
 if not scene.exists():
  (Path(ram)/'work/01').mkdir(exist_ok=True,parents=True)
  shutil.copyfile(temp/'GT/gt.json',Path(ram)/'work/01/gt.json')
  shutil.copyfile(Q/'locked.json',Path(ram)/'locked.json')
  sp.run([blender,'-b','-Y',V/'05_Models/ZHEC/ZHEC.blend','--python-exit-code','1','-P',A/'render.py'],env=env,check=True)
 with (Q/'animation.log').open('w') as output:
  sp.run([blender,'-b','-Y',scene,'--python-exit-code','1','-P',A/'verify_animation.py'],env=env,stdout=output,check=True)
 sums={n:h for h,n in (x.split() for x in (qa/'source.sha256').read_text().splitlines())}
 assert set(sums)==set(names[:7])
 checks={}
 for n,h in sums.items():
  src,=temp.glob('*/'+n);assert digest(src)==h
  checks[str(Path(src.parent.name)/B/i/n)]=h
 store(temp/'Reg/SHA256SUMS',''.join(f'{h}  {n}\n' for n,h in checks.items()))
 files={};s=Share()
 try:
  for src in sorted(temp.rglob('*'),key=lambda f:f.name=='verified.json'):
   if not src.is_file():continue
   cat,*rel=src.relative_to(temp).parts
   assert cat in ['Cal','Reg','GT']
   p=Path(cat)/B/i/Path(*rel);h=digest(src)
   if s.stat(p):assert s.sha(p)==h
   else:
    with src.open('rb') as f:s.put(p,f,h)
   files[str(p)]=h
  if spec['role']=='cargo':
   p=Path('GT')/B/i/scene.name;h=digest(scene)
   if s.stat(p):assert s.sha(p)==h
   else:
    with scene.open('rb') as f:s.put(p,f,h)
   files[str(p)]=h
  store(Q/'case-01.json',files)
 finally:s.close()
 print('MQ verified',len(files),flush=True)

def publish(B,review):
 q=R/'Reg'/B/'QA';f=q.parent;v=get(f/'01/verified.json');spec=get(q/'locked.json')['01']
 assert review.strip() and spec['stand']==v['stand'] and spec['model']==v['model']
 cargo=spec['role']=='cargo'
 assert (v['stand'],v['model'])==(('307','B757-200F') if cargo else ('105','A320-200'))
 assert v['rays']==v['matched'] and v['bar']==2 and 'PASS' in (q/'animation.log').read_text()
 assert digest(q/'locked.json')==(q/'lock.sha256').read_text().split()[0] and digest(R/'Reg/StandLibrary/stand_library.json')==(q/'stand-input.sha256').read_text().split()[0]
 files=get(q/'case-01.json');s=Share()
 try:
  for k,h in files.items():
   assert s.sha(k)==h,k
 finally:s.close()
 store(q/('cargo-approved' if cargo else 'pilot-approved'),review+'\n')
 store(f/'stands.json',{'01':v['stand']})
 store(f/'cases.json',[dict(v,airport='ZHEC',seed=spec['seed'],role=spec['role'],approved=True)])
 store(f/'inventory.csv','id,airport,stand,model,role,seed,target_bar,frames,points,rays,matched,drift_m,mount_y_m\n01,ZHEC,'+','.join([v['stand'],v['model'],spec['role']])+','+str(spec['seed'])+',2,900,'+','.join(str(v[n]) for n in ['points','rays','matched','drift_m','mount_y_m'])+'\n')
 store(f/'README.md',f'''# 鄂州花湖机场 · {B} · 01

{v["stand"]} 号{"货机位" if cargo else "客机位"} {v["model"]}。使用 ZHEC.blend 的原始机体、起落架和涂装，将同一架静态飞机改为动画，保留其他 99 架、地形、机坪、灯杆、廊桥及设备。沿 XP12 的 {get(R/'GT'/B/'01/gt.json')['path_source'].removeprefix('XP12 ')} 最后转弯进位。前轮目标为第 2 条停位线，距最前一条 {spec["layout"]["stop_lines"][1]["x_m"]} m。直线段最大横移 {v["drift_m"]} m，最后 4 秒静止。机位库原点在首线，GT 中 stand_to_world 为目标线坐标系，stand_origin_to_world 为首线坐标系。+X 沿中心线指向机尾，+Y 朝 +X 时向左，+Z 向上。GT 中 nosewheel_m、centerline 和 stop_lines.ends 为雷达系米坐标。第 k 帧从 k/10 秒起扫，Blender 帧号为 k+1。

传感器安装在{"货站 3 号机坪独立立杆横臂上，B757-200F 沿用 B757-200 的前轮停位线" if cargo else "航站楼外墙前 0.5 m"}，离机坪平面 6 m，横向偏移 {v["mount_y_m"]} m。雷达到相机外参沿用工程内 20261222-155310.jpg 对应矩阵。相机采用 20 mm 镜头、36 mm 画幅宽度及零畸变假设。RGB 在 wellocean 上用 Cycles OptiX 渲染。扫描采用同一场景与轨迹，有限量程内按物理遮挡及贴花 Alpha 求交。OT128 标准模式近似仿真，全周 128 线、10 Hz、600 rpm、0.2°、单回波，按通道时间插值，沿用 SDK 通用角度和发射时序表、近似材质反射、测距噪声与微振。时间戳使用仿真时钟。缺少设备序列号对应内参、固件版本及实测参考包，状态占位不作有效测量，未验证实机等效性。原地景未提供动态廊桥、车辆及人员。

两路 1280×720、10 Hz、900 帧。点云回放由最终 OT128.pcap 经禾赛 SDK 离线解码生成。逐包核对 CRC、序号、时间、方位和距离。QA 中保留遮挡射线、双路对照、安装和碰撞记录。样本清单相对路径以 ZHEC 目录为根。盲测时隔离真值及验收材料，仅供内部仿真。

{review}
''')
 for p in [f/'README.md',f/'inventory.csv',f/'cases.json',f/'stands.json',*q.iterdir()]:
  if p.is_file() and p.name!='progress.json' and 'receipt' not in p.name:files[str(p.relative_to(R))]=digest(p)
 store(f/'files.sha256',''.join(f'{h}  {n}\n' for n,h in sorted(files.items())))
 entries=[('机位线库 v2 · 151 个机位 · 523 条停位线','Reg/StandLibrary/stand_library.html'),('机位线 JSON','Reg/StandLibrary/stand_library.json'),('模板编辑', 'Reg/StandLibrary/editor.html'),('关键帧标注', 'Reg/StandLibrary/annotate.html'),('核对表', 'Reg/StandLibrary/audit.csv'),('文件校验', 'Reg/StandLibrary/SHA256SUMS'),('机位线数据包与俯视图','Reg/ZHEC_StandLibrary_v2.zip')]
 for path in sorted((R/'Reg').glob('ZHEC_*/cases.json')):
  batch=path.parent.name
  for case in get(path):
   if not case.get('approved'):continue
   i=case['id']
   entries.extend([(batch+' · '+i+' · '+case['stand']+' · '+case['model'],f'Reg/{batch}/README.md'),('RGB 靠泊视频',f'Cal/{batch}/{i}/rgb.mp4'),('点云回放',f'Cal/{batch}/{i}/lidar.mp4'),('OT128 PCAP',f'Reg/{batch}/{i}/OT128.pcap'),('逐帧真值',f'GT/{batch}/{i}/gt.json'),('机位线真值',f'GT/{batch}/{i}/lines.csv'),('验收结果',f'Reg/{batch}/{i}/verified.json'),('双路核验',f'Reg/{batch}/{i}/QA/stages.jpg'),('校验清单',f'Reg/{batch}/files.sha256')])
   if case['role']=='cargo':
    entries.append(('Blender 动画工程（含真值）',f'GT/{batch}/{i}/{batch}_{case["stand"]}_{case["model"]}.blend'))
 assert len(entries)>=12 and all((R/k).is_file() for _,k in entries)
 store(R/'index.md','# ZHEC · 鄂州花湖机场\n\nCal 保存双路视频，Reg 保存机位库、雷达数据和验收记录，GT 独立保存真值。\n\n'+''.join(f'- [{n}]({k})\n' for n,k in entries))
 store(R/'index.html','''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>ZHEC · 鄂州花湖机场</title><style>body{max-width:890px;margin:5vh auto;padding:0 5%;background:#f3f7f8;color:#193646;font:16px/1.7 system-ui}a{display:block;background:white;color:#006556;text-decoration:none;padding:9px 18px;border-radius:7px;margin:6px 0;overflow-wrap:anywhere}a:hover{background:#d4eee7}a.batch{margin-top:26px;background:#173f4a;color:white;font-weight:600}</style><h1>ZHEC · 鄂州花湖机场</h1><p>Cal 保存双路视频，Reg 保存机位库、雷达数据和验收记录，GT 独立保存真值。</p>'''+''.join('<a class="'+('batch' if n.startswith('ZHEC_') else 'item')+'" href="'+k+'">'+n+'</a>' for n,k in entries)+'</html>')
