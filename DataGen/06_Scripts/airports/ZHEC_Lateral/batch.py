"""Single-writer coordinator for the ZHEC apron-3 training set."""
from delivery import *
from zoneinfo import ZoneInfo
import collections, argparse, random
start=datetime.datetime(2026,12,28,0,tzinfo=ZoneInfo('Asia/Shanghai'))
REG=M/'Reg'/B; QA=REG/'QA'; GT=M/'GT'/B
plan=get(A/'planned.json');mounts=get(A/'mounts.json')
ph='ce0d838fef09630a1ae5e30c91a6948fc807eb7c8bf0476455764ab4dac249dd'
mh='01dd561892eceac4e864da252a23cbf241af034bf2b755cc87d0c80ceaf9b141'
ah='3942c80d7e445db0f86bfbaf6195aa8cb3ef8e8cedb50e0680c4d48f28e29926'
sh='c835c88b9602fad3029f72241e88ff3516d5939b74782e1095e0184cd3b64d6f'
worker='06_Scripts/airports/ZHEC_Lateral'
pilos=list(plan)[:12]
target=__import__('os').environ['VDGS_FEISHU_USER_ID']
chat=__import__('os').environ['VDGS_FEISHU_CHAT_ID']
assert __debug__ and list(plan)==[f'{n:04}' for n in range(1,1201)]
assert digest(A/'planned.json')==ph and digest(A/'mounts.json')==mh
assert len(set(v['seed'] for v in plan.values()))==1200
assert digest(A.with_name('ZHEC1200')/'aircraft.blend')==ah
expected={g:(300 if g in ('333','348') else 50 if g in ('313','314') else 25) for g in mounts}
assert collections.Counter(p['stand'] for p in plan.values())==expected
assert collections.Counter(p['model'] for p in plan.values())==dict.fromkeys([plan[i]['model'] for i in pilos],100)
assert len(set(plan[i]['model'] for i in pilos))==12 and len(mounts)==24
assert len(set((v['stand'],v['model'],v['route']) for v in plan.values()))==234
assert len(set((v['stand'],v['model']) for v in plan.values()))==118
for g,x in mounts.items():
 assert x['stand']==g and all(4.76<=a[2]<=5.56 for a in x['position_in_stand_m'].values())
 lx,y,h=x['position_in_stand_m']['lidar']
 assert -16.4<=lx<=-15.6 and -3<=y<=3 and y==x['mast_lateral_m']
 assert y==random.Random(f"ZHEC/mast-y/{x['installation_seed']}").uniform(-3,3)
 assert all(v['sensor_sha256']==hashlib.sha256(json.dumps(x,sort_keys=True).encode()).hexdigest() for v in plan.values() if v['stand']==g)
def remote(cmd,**kw):
 return sp.run(['wellocean','set -eu; cd ~/mingqi_workspace/VDGS; '+cmd],check=True,**kw)
def local_date():
 assert datetime.datetime.now(tz=start.tzinfo)>=start,'Do not predate the lateral installation plan.'
def notify(n):
 local_date()
 assert 50<=n<=len(plan) and n%50==0
 key=f'zhec-lateral-20261228-{n:04}'
 receipt=QA/f'notice-{n:04}.json'
 if receipt.exists():result=get(receipt)
 else:
  message=f'鄂州花湖 ZHEC · 3 号货机坪训练集 · {B}\n已验收 {n}/1200 组（{n/12:.1f}%）。RGB、纯点云回放、OT128 PCAP 和逐帧 GT 已写入 MQ。'
  if n==1200:message+='\n本批全部完成，覆盖 24 个机位、12 种机型，每种 100 组。目录 ~/MQ/VDGS/ZHEC/Reg/'+B+'/index.html'
  temp=Path('/run/user')/str(os.getuid())/(key+'.json')
  if not temp.exists():
   cmd=['lark-cli','im','+messages-send','--as','bot','--user-id',target,'--text',message,'--idempotency-key',key]
   r=sp.run(cmd,capture_output=True,text=True,timeout=90,check=True)
   temp.write_text(r.stdout)
  result=get(temp)
  assert result['ok'] and result['data']['chat_id']==chat and result['data']['message_id'].startswith('om_')
  write(receipt,dict(ok=True,data=result['data'],group_count=n,key=key,text=message))
  assert get(receipt)['data']==result['data']
  temp.unlink()
 assert result['ok'] and result['data']['chat_id']==chat and result['data']['message_id'].startswith('om_')
 return result['data']['message_id']
notice_backlog=set()
def send_due(n):
 if n and n%50==0 and n<len(plan):notice_backlog.add(n)
 for milestone in sorted(notice_backlog):
  try:notify(milestone)
  except Exception as error:
   print(now(),'notice pending',milestone,type(error).__name__,flush=True)
   break
  notice_backlog.discard(milestone)
def required(p,data):
 if not p.exists():write(p,data)
 assert p.read_bytes()==data
def assert_routes():
 assert 'LIMITS_OK 72' in (A/'limits.log').read_text()
 expected={(v['stand'],v['model'],str(v['route'])) for v in plan.values()}
 lines=[line.split() for line in (A/'swept.log').read_text().splitlines() if line.startswith('clearance ')]
 assert len(lines)==len(expected)==234 and all(row[4:]==['{}'] for row in lines)
 assert {tuple(row[1:4]) for row in lines}==expected
 assert 'INSTALLATION_CHECK_OK 118' in (A/'remote-sites.log').read_text()
def prepare():
 local_date();guard(M)
 assert digest(V/'05_Models/ZHEC/ZHEC.blend')==sh
 if not (QA/'locked.json').exists():
  assert not any((M/sub/B).exists() for sub in ['GT','Cal','Reg','CONFIG']),'Check existing partial batch before continuing'
  assert M.space()>1300000000000
 required(QA/'locked.json',(A/'planned.json').read_bytes())
 required(GT/'mounts.json',(A/'mounts.json').read_bytes())
 required(QA/'lock.sha256',(ph+'  locked.json\n').encode())
 required(QA/'scene.sha256',(sh+'  05_Models/ZHEC/ZHEC.blend\n').encode())
 required(QA/'aircraft.sha256',(ah+'  aircraft.blend\n').encode())
 required(QA/'limits.log',(A/'limits.log').read_bytes())
 required(GT/'offsets.csv',(A/'offsets.csv').read_bytes())
 required(QA/'swept.log',(A/'swept.log').read_bytes())
 required(QA/'distribution.csv',(A/'distribution.csv').read_bytes())
 assert 'INSTALLATION_CHECK_OK 118' in (A/'remote-sites.log').read_text()
 assert_routes()
 required(QA/'remote-sites.log',(A/'remote-sites.log').read_bytes())
 manifest=ph+'  locked.json\n'+mh+'  mounts.json\n'
 remote(f'echo "{ah}  06_Scripts/airports/ZHEC1200/aircraft.blend" | sha256sum -c -; echo "{sh}  05_Models/ZHEC/ZHEC.blend" | sha256sum -c -; test "$(findmnt -no FSTYPE -T /dev/shm)" = tmpfs; mkdir -p {ram}; cd {ram}; cp -n ~/mingqi_workspace/VDGS/{worker}/planned.json locked.json; cp -n ~/mingqi_workspace/VDGS/{worker}/mounts.json .; cat >lock.sha256; sha256sum -c lock.sha256',input=manifest.encode(),timeout=100)
def render(i):
 local_date();guard(M)
 assert i in plan
 print(now(),'compute',i,plan[i]['stand'],plan[i]['model'],flush=True)
 remote('bash '+worker+'/worker.sh '+i,timeout=1500)
def cleared(i):
 assert i in plan and (QA/f'ingest-{i}.json').exists()
 remote(f'cd {ram}; test "$(findmnt -no FSTYPE -T .)" = tmpfs; flock -n {i}.lock rm -rf -- {i} work/{i}',timeout=90)
def publish(rows):
 if not rows:return
 n=len(rows)
 assert set(rows)<=plan.keys()
 rows=dict(sorted(rows.items()))
 write(REG/'cases.json',list(rows.values()))
 write(REG/'stands.json',{i:p['stand'] for i,p in rows.items()})
 t=io.StringIO();w=csv.DictWriter(t,fieldnames=list(next(iter(rows.values()))))
 w.writeheader();w.writerows(rows.values());write(REG/'inventory.csv','\ufeff'+t.getvalue())
 write(REG/'README.md',f"""# 鄂州花湖机场 · 3 号货机坪训练集

{B} 已验收 {n} / 1200 组。每组时长 90 秒，10 Hz，含最后转弯和停稳。编号按四位数关联四个目录。

- Cal/{B}/编号/ 下的 rgb.mp4 为 4096×3000 原畸变画面，lidar.mp4 为 1280×720 纯点云回放。
- Reg/{B}/编号/ 有 OT128.pcap、相机内参与雷达到相机变换 camera.json、angles.csv、fire.csv、验收 verified.json、校验清单和 QA/。
- CONFIG/{B}/编号/config.json 单独保存机位号、雷达系中心线及停位线端点、停位线条数、各线编号、适用机型及目标标记。
- GT/{B}/编号/ 有 gt.json 和 lines.csv。GT/{B}/mounts.json 按机位保存安装位姿。机位系以首条停位线与中心线的交点为原点，+X 沿线向外，+Z 向上，单位米。
- 24 个无廊桥机位，每机位一次固定安装。立杆轴心在机位中心线左右各 3 米内，面向来机时左正右负。GT 下 offsets.csv 记录每个机位的偏移。12 种机型各 100 组，机位分配详见 QA/distribution.csv。333 和 348 各 300 组，313 和 314 各 50 组，其余 20 个机位各 25 组。优先按机型及机位分层抽样，注意宽体机的背景集中。
- 使用花湖机场场景及 XP12 标线和机位，6 种飞机从现有机队资产独立追加，机场设施及周边遮挡仍为花湖。原 20 个机位使用 XP12 曲线，新增 E 类机位按机位轴线和滑行线交点拟合相切转弯。313 机位仅用 118 号进场路线，另一侧的路线与邻机冲突。机坪平面化，部分起落架为仿真建模。停位按标线上的机型族匹配，B777-200ER 对应 B777-200，B777-300ER 对应 B777-300，B757-200F 对应 B757-200，A320neo 对应 A320。
- 不含外参估计、3D 映射或对齐视频。建议在覆盖所有机型的前提下按机位划分训练与验证集，避免相同固定背景出现在两边。训练输入请排除含目标标记的 CONFIG、GT、QA、计划、校验和文件名中的标签信息。
""")
 page=[f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>ZHEC · 训练集</title><style>body{{font:16px/1.7 system-ui;margin:3% auto;max-width:1050px;color:#173346}}a{{color:#006b61;margin-right:14px}}td,th{{text-align:left;padding:6px 15px;border-bottom:1px solid #dae3ed}}</style><h1>ZHEC · 3 号货机坪 · {n} / 1200 组</h1><a href="README.md">说明</a><a href="inventory.csv">清单</a><a href="../../GT/{B}/mounts.json">安装参数</a><table><tr><th>编号</th><th>机位</th><th>机型</th><th>数据</th></tr>']
 for i,p in rows.items():
  links=[(f'../../Cal/{B}/{i}/rgb.mp4','RGB'),(f'../../Cal/{B}/{i}/lidar.mp4','点云'),(f'{i}/OT128.pcap','PCAP'),(f'../../GT/{B}/{i}/gt.json','GT'),(f'../../GT/{B}/{i}/lines.csv','机位线'),(f'../../CONFIG/{B}/{i}/config.json','机位配置'),(f'{i}/verified.json','验收'),(f'{i}/QA/stages.jpg','预览')]
  page.append(f'<tr><td>{i}</td><td>{p["stand"]}</td><td>{p["model"]}</td><td>'+''.join(f'<a href="{path}">{title}</a>' for path,title in links)+'</td></tr>')
 write(REG/'index.html',''.join(page)+'</table></html>')
 for ext in ['md','html']:
  path=M/f'index.{ext}';src=path.read_text()
  if B in src:continue
  link=f'Reg/{B}/index.html';title='ZHEC · 3 号货机坪训练集 · '+B
  if ext=='md':dst=src.rstrip()+f'\n- [{title}]({link})\n'
  else:
   assert '</html>' in src
   dst=src.replace('</html>',f'<a class="item" href="{link}">{title}</a></html>')
  assert path.read_text()==src;write(path,dst)
def state(kind,n,**kw):
 write(QA/'progress.json',dict(state=kind,accepted=n,total=1200,batch=B,updated=now(),**kw))
 print(now(),kind,n,kw,flush=True)
def approved(i):
 return i not in pilos or (QA/f'review-{i}.json').exists()
def accept(i,rows,retries=()):
 spec=plan[i];assert approved(i) and (QA/f'ingest-{i}.json').is_file()
 v=get(REG/i/'verified.json')
 assert v['id']==i and v['matched']==v['rays']>=384 and v['stand']==spec['stand'] and v['model']==spec['model'] and v['frames']==900
 row={k:v[k] for k in ('id','stand','model','frames','drift_m','rays','points','bar')}
 row.update(airport='ZHEC',mast_lateral_m=mounts[spec['stand']]['mast_lateral_m'],seed=spec['seed'],route=spec['route'],role=spec['aircraft_role'])
 write(QA/f'case-{i}.json',row);rows[i]=row
 n=len(rows)
 if n%50==0 and n<len(plan):notice_backlog.add(n)
 if n in (1,12) or n%10==0:publish(rows)
 state('running',n,pending_retries=list(retries))
 send_due(n)
def complete(rows):
 assert list(rows)==list(plan)
 hashes={};rays=0
 for i in plan:
  h=get(QA/f'ingest-{i}.json')
  for path in ['Reg/{}/{}'+'/OT128.pcap','Cal/{}/{}/rgb.mp4','Cal/{}/{}/lidar.mp4','GT/{}/{}/lines.csv','GT/{}/{}/gt.json','CONFIG/{}/{}/config.json']:
   k=path.format(B,i)
   assert len(h[k])==64 and (M/k).stat().st_size>0
  assert (REG/i/'OT128.pcap').stat().st_size==712800024
  config=M/'CONFIG'/B/i/'config.json'
  assert digest(config)==h[str(config.relative_to(M))]
  hashes.update(h);rays+=rows[i]['rays']
 assert collections.Counter(r['model'] for r in rows.values())==dict.fromkeys([plan[i]['model'] for i in pilos],100)
 assert collections.Counter(r['stand'] for r in rows.values())==expected
 assert len(get(REG/'cases.json'))==1200 and get(REG/'stands.json')=={i:p['stand'] for i,p in plan.items()}
 write(REG/'files.sha256',''.join(f'{h}  {p}\n' for p,h in sorted(hashes.items())))
 write(QA/'complete.json',dict(groups=1200,video_files=2400,pcap=1200,configs=1200,rays=rays,updated=now(),hashes=len(hashes)))
 assert len(set(notify(n) for n in range(50,1201,50)))==24
 state('finished',1200,notices=24)
def run_pending(rows,ingested,indexes):
 import case_retry
 import traceback
 from share import path as nfs_path
 # Missing IDs are valid while older jobs wait for a retry.
 waiting={}
 due={}
 def marker(i):
  return QA/f'retry-{i}.json'
 def registered(i):
  return i in rows or (QA/f'case-{i}.json').is_file() or (QA/f'ingest-{i}.json').is_file()
 for i in plan:
  if i in rows:continue
  if marker(i).name in indexes:
   entry=get(marker(i))
   assert entry['id']==i and entry['seed']==plan[i]['seed']
   waiting[i]=entry
   due[i]=entry['retry_at']
 def reset(i):
  case_retry.ensure_case(i,plan)
  guard(M)
  if registered(i):raise RuntimeError(f'Already registered {i}')
  assert digest(QA/'locked.json')==ph
  case_retry.clear_partial(M,B,i,plan,QA,rows,client(),nfs_path)
  case_retry.clear_tmp(Path(ram),[Path(ram)/'staging'/i])
  remote(f'test "$(findmnt -no FSTYPE -T {ram})" = tmpfs; '
         f'flock -w 8 {ram}/{i}.lock python3 {worker}/case_retry.py {i} {plan[i]["seed"]} {ph}',timeout=45)
  print(now(),'cleared failed case',i,flush=True)
 def compute(i):
  # No shared-disk product may be deleted after a successful ingest.
  if registered(i):return
  if i in waiting and waiting[i]['reset_required']:
   reset(i)
  render(i)
 def ingest(i):
  if not (QA/f'ingest-{i}.json').is_file():
   receive(i)
  assert (QA/f'ingest-{i}.json').is_file()
 def persist(path,data):
  try:write(path,data)
  except OSError as err:
   print(now(),'retry metadata pending',path.name,err,flush=True)
 def failure(i,stage,error):
  traceback.print_exception(error)
  previous=waiting.get(i,{})
  attempts=previous.get('failures',0)+1
  delay=case_retry.delay(attempts)
  entry=dict(id=i,seed=plan[i]['seed'],failures=attempts,stage=stage,updated=now(),
             error=type(error).__name__,retry_at=time.time()+delay,reset_required=True)
  waiting[i]=entry
  # Persist intent before cleanup. An interrupted cleanup is safe to repeat.
  persist(marker(i),entry)
  try:
   if not registered(i):reset(i)
   entry['reset_required']=False
  except Exception as cleanup_error:
   traceback.print_exception(cleanup_error)
   entry['cleanup_error']=type(cleanup_error).__name__
   entry['retry_at']=time.time()+max(delay,30)
  persist(marker(i),entry)
  try:state('running',len(rows),pending_retries=sorted(waiting),last_failure=i,attempts=attempts)
  except OSError as err:print(now(),'progress unavailable',err,flush=True)
  print(now(),'retry scheduled',i,stage,attempts,entry['retry_at'],flush=True)
  return entry['retry_at']
 def commit(i):
  r=waiting.get(i)
  if i not in rows:
   accept(i,rows,sorted(set(waiting)-{i}))
  else:
   # A previous attempt reached the case receipt but failed publishing the index.
   publish(rows)
   state('running',len(rows),pending_retries=sorted(set(waiting)-{i}))
   send_due(len(rows))
  waiting.pop(i,None)
  if r:
   persist(marker(i),dict(r,resolved=now(),reset_required=False))
  try:
   cleared(i)
  except Exception as cleanup_error:
   # Already verified on MQ. Keep the accepted ID even if tmpfs cleanup fails.
   traceback.print_exception(cleanup_error)
   cleanup_backlog.add(i)
  for other in list(cleanup_backlog):
   try:cleared(other)
   except Exception:continue
   cleanup_backlog.discard(other)
 cleanup_backlog=set()
 pending=[i for i in plan if i not in rows]
 received=set(ingested)
 pending.sort(key=lambda i:i not in received)
 print(now(),'auto-retry enabled',len(rows),'accepted',len(pending),'pending',flush=True)
 case_retry.drive(pending,compute,ingest,commit,failure,due)

def run():
 local_date()
 lock=open('/run/user/'+str(os.getuid())+'/'+B+'.lock','a')
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 prepare()
 indexes=set(p.name for p in QA.iterdir())
 if 'progress.json' in indexes and get(QA/'progress.json')['state']=='finished':return
 rows={i:get(QA/f'case-{i}.json') for i in plan if f'case-{i}.json' in indexes}
 assert all(row['id']==i and row['seed']==plan[i]['seed'] and f'ingest-{i}.json' in indexes for i,row in rows.items())
 if rows:
  state('running',len(rows),phase='resuming')
  publish(rows)
  notice_backlog.update(range(50,min(len(rows),1199)+1,50))
  send_due(0)
 ingested=[i for i in plan if f'ingest-{i}.json' in indexes]
 assert set(rows)<=set(ingested)
 if ingested and ingested[-1] in rows:
  try:cleared(ingested[-1])
  except Exception as error:print(now(),'temporary cleanup deferred',type(error).__name__,flush=True)
 for i in pilos:
  if i not in ingested:
   render(i);receive(i);cleared(i)
 if not all(approved(i) for i in pilos):
  state('REVIEW',len(rows),ids=pilos)
  while not all(approved(i) for i in pilos):time.sleep(10)
 for i in pilos:
  if i not in rows:accept(i,rows)
 run_pending(rows,ingested,indexes)
 rows=dict(sorted(rows.items()))
 publish(rows)
 complete(rows)
if __name__=='__main__':
 cli=argparse.ArgumentParser()
 cli.add_argument('action',choices=['check','run','status','approve'])
 cli.add_argument('--id',choices=pilos);cli.add_argument('--review')
 args=cli.parse_args();guard(M)
 if args.action=='check':
  print(B,len(plan),'MQ free',M.space(),'start',start,'existing',REG.exists())
  assert digest(V/'05_Models/ZHEC/ZHEC.blend')==sh
  assert digest(M/'Reg/StandLibrary/stand_library.json')=='b19c4083858c27b206255474f71bfc57fbe0b6d0c6d37e70c12e10f4f029346b'
  assert_routes()
  print('Plan, geometry and source hashes verified')
 elif args.action=='run':run()
 elif args.action=='status':
  print(get(QA/'progress.json') if (QA/'progress.json').exists() else 'waiting for initial review')
 elif args.action=='approve':
  local_date();i=args.id
  assert i in pilos and args.review and len(args.review.strip())>15 and not approved(i)
  assert (QA/f'ingest-{i}.json').exists() and (REG/i/'QA/stages.jpg').exists()
  write(QA/f'review-{i}.json',dict(id=i,review=args.review,updated=now(),verified=get(REG/i/'verified.json')))
