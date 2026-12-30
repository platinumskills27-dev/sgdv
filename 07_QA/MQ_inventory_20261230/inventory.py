import os,json,datetime,collections,sys,re,concurrent.futures,shutil
from pathlib import Path
D=Path(os.environ['D']);L=Path(os.environ['L']);B=os.environ['B']
rd=lambda p:json.loads(p.read_bytes())
qa=D/'ZHEC/Reg'/B/'QA'
snap=rd(L/(sys.argv[1]+'.json'))
assert not snap['errors'] and not snap['links']
files=snap['files']
p=rd(qa/'progress.json')
names={B:'横向偏移训练集','ZHEC346_20261224':'346 机位固定安装','ZHEC_TEST10_20261228':'横向偏移测试','ZHEC_Shift6_20261228':'设备后移 6 米','ZHEC_MastPilot_20261228':'立杆试验','ZHEC_20261224_144326_8c13e9eb':'105 机位试验','ZHEC_20261224_145656_4f12d958':'307 机位试验','Fleet200_20261223':'Fleet 200','Fleet100_20261223':'Fleet 100','Fleet50_20261223':'Fleet 50','Fleet30':'Fleet 30','Blind10':'盲测 A','Blind10B':'盲测 B','Pilot_A380_G518':'G518 试验'}
def group(b):
 return '批量' if b in [B,'ZHEC346_20261224'] or b.startswith('Fleet') else ('测试与盲测' if b.startswith('Blind') or 'TEST' in b else '单组试验')
def digi(x):return x in files and files[x]>0
rows=[];info={};pairs={};official=set()
cache=L/'receipts.json';hist=rd(cache) if cache.exists() else {}
def at(i):
 a=qa/f'case-{i}.json';h=qa/f'ingest-{i}.json'
 z=[a.stat().st_mtime_ns,h.stat().st_mtime_ns]
 if i not in hist or z!=hist[i][0]:
  hist[i]=[z,rd(a),{k:v for k,v in rd(h).items() if k.endswith(('OT128.pcap','/rgb.mp4','/lidar.mp4','/gt.json'))}]
 return hist[i][1:]
for b,title in names.items():
 c='ZHEC' if b.startswith('ZHEC') else 'ZBAA'
 r=D/c/'Reg'/b
 info[b]={'title':title,'city':c,'group':group(b)}
 if b==B:
  ids=sorted(m[1] for k in files if (m:=re.fullmatch('ZHEC/Reg/'+b+r'/QA/case-(\d{4})\.json',k)))
  with concurrent.futures.ThreadPoolExecutor(5) as pool:
   data=list(pool.map(at,ids))
  cache.write_text(json.dumps(hist))
  print('receipts',len(data),'progress',p['accepted'])
  hashes={k:v for x,h in data for k,v in h.items()};a=[x for x,h in data]
 else:
  hashes={k:v for v,k in (x.strip().split(None,1) for x in (r/'files.sha256').read_text().splitlines() if x.strip())}
  if (r/'cases.json').exists():
   a=rd(r/'cases.json');a=list(a.values()) if isinstance(a,dict) else a
  else:
   a=[rd(r/'0001/verified.json')];gt=rd(D/c/'GT'/b/'0001/gt.json');a[0].update(role=gt['role'],seed=gt['seed'])
 for x in a:
  i=x['id'];s=b+('/'+i if i else '')
  keys=[f'Cal/{s}/rgb.mp4',f'Cal/{s}/lidar.mp4',f'Reg/{s}/OT128.pcap',f'GT/{s}/gt.json']
  line=f'GT/{s}/'+x.get('linefile','lines.csv')
  for k in keys+[line]:assert digi(c+'/'+k),(s,k)
  for k in keys:assert re.fullmatch(r'[a-f0-9]{64}',hashes[k]),(s,k)
  official.update(c+'/'+k for k in keys+[line])
  cfg=digi(f'{c}/CONFIG/{s}/config.json')
  if b==B:assert cfg and digi(f'{c}/Reg/{s}/verified.json')
  role=x.get('role','passenger')
  assert role in ('passenger','freighter','cargo')
  row=[b,i,str(x['stand']),x['model'],'客机' if role=='passenger' else '货机',x.get('seed'),int(cfg),int(digi(f'{c}/Cal/{s}/alignment.mp4')),'']
  h=hashes[keys[2]]
  if h in pairs:
   prior,sk=pairs[h];row[-1]=prior[0]+'/'+prior[1]
   print('repeat',s,row[-1],[sk[n]==hashes[k] for n,k in enumerate(keys)])
  else:pairs[h]=(row,[hashes[k] for k in keys])
  rows.append(row)
assert len(set((x[0],x[1]) for x in rows))==len(rows)
libs={}
for c in ['ZHEC','ZBAA']:
 lib=rd(D/c/'Reg/StandLibrary/stand_library.json')
 libs[c]=[len(lib['stands']),sum(len(lib['layouts'][x['layout_id']]['stop_lines']) for x in lib['stands'].values())]
def inc(d,k,n):
 if k not in d:d[k]=[0,0]
 d[k][0]+=1;d[k][1]+=n
folder={};typ={};stats={};aux={};pending=[]
for k,n in files.items():
 if k=='MQ_inventory.html':continue
 a=k.split('/');c=a[0] if a[0] in libs else '根目录';f=a[1] if len(a)>2 else '索引';b=a[2] if len(a)>3 else ''
 inc(folder.setdefault(c,{}),f,n)
 if b in names:inc(stats,b,n)
 if k in official:
  t={'OT128.pcap':'仿真 PCAP','rgb.mp4':'RGB 视频','lidar.mp4':'点云视频','gt.json':'逐帧 GT'}.get(a[-1],'机位线 CSV')
 elif f=='Site':t='现场数据与浏览器'
 elif a[-1]=='config.json' and f=='CONFIG':t='机位 CONFIG'
 elif k.endswith('/alignment.mp4'):t='对齐视频'
 elif k.endswith('/result.mp4'):t='端到端结果视频'
 elif k.endswith('.mp4'):t='其他视频'
 else:t='验收、映射与其他文件'
 inc(typ,t,n)
 if f=='Site':inc(aux,'现场 PCAP' if k.endswith('.pcap') else '现场辅助资料',n)
 if 'StandLibrary' in k:inc(aux,'机位库',n)
 if b.startswith('E2E_'):inc(aux,'端到端评估',n)
 if b==B and len(a)>4 and a[3].isdigit() and a[3] not in ids:pending.append(a[3])
for b in info:info[b]['size']=stats[b][1]
disk=shutil.disk_usage(D)
report=dict(batch=info,rows=rows,lib=libs,folders=folder,types=typ,aux=aux,progress=p,disk=list(disk),time=datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),pending=sorted(set(pending)))
print('all',len(rows),len(pairs),'types',typ,'libs',libs,'aux',aux)
for c in libs:
 a=[x for x in rows if info[x[0]]['city']==c];print(c,len(a),sum(y[1] for y in folder[c].values()),collections.Counter(x[4] for x in a),len(set(x[3] for x in a)),len(set(x[2] for x in a)))
print('pending',report['pending'], 'groups',collections.Counter(info[x[0]]['group'] for x in rows))
if sys.argv[1]!='initial':
 assert p['accepted']==len(ids) and not pending
 assert sum(1 for k in files if k.endswith('OT128.pcap'))==len(rows)
(L/'report.json').write_text(json.dumps(report,ensure_ascii=False,separators=(',',':')))
