import subprocess as sp, json, hashlib, time,os,csv,io,tarfile
from pathlib import Path
target=__import__('os').environ['VDGS_FEISHU_USER_ID']
base=Path.home()/'mingqi_workspace/VDGS/08_Exports/Fleet30'
base.mkdir(exist_ok=True,parents=True)
inputs=['verified.json','rgb.mp4','lidar.mp4','rgb.png','lidar.png','lines.csv','gt.json','SHA256SUMS','angles.csv','fire.csv']
for i in range(1,31):
 key=f'{i:02d}';folder=base/key;folder.mkdir(exist_ok=True)
 os.chdir(folder)
 if not Path('local.ok').exists():
  while True:
   cmd=f'cd ~/mingqi_workspace/VDGS/08_Exports/Fleet30/{key} && test -s verified.json && tar cf - '+ ' '.join(inputs)
   res=sp.run(['wellocean',cmd],capture_output=True)
   if res.returncode==0:break
   time.sleep(20)
  with tarfile.open(fileobj=io.BytesIO(res.stdout)) as tar:
   for name in inputs:Path(name).write_bytes(tar.extractfile(name).read())
  for line in Path('SHA256SUMS').read_text().splitlines():
   digest,name=line.split()
   if name!='OT128.pcap':assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==digest
  Path('local.ok').touch()
 z=json.loads(Path('verified.json').read_text());assert z['id']==key
 for name in ['rgb','lidar']:
  receipt=Path(name+'.receipt.json')
  if receipt.exists() and json.loads(receipt.read_text()).get('ok'):continue
  file=f"{key}_{z['model']}_{z['stand']}_{name}.mp4"
  Path(file).write_bytes(Path(name+'.mp4').read_bytes())
  for tries in range(3):
   cmd=['lark-cli','im','+messages-send','--as','bot','--user-id',target,'--video',file,'--video-cover',name+'.png','--idempotency-key',f'vdgs-fleet30-full-1222-{key}-{name}']
   rs=sp.run(cmd,capture_output=True)
   try:result=json.loads(rs.stdout)
   except ValueError:result={'ok':False,'error':rs.stderr.decode()[:400]}
   receipt.write_text(json.dumps(result))
   if result.get('ok') and result['data'].get('message_id'):break
   print('send error',key,name,result.get('error'));time.sleep(15)
  else:raise RuntimeError(file)
  print('sent',file,result['data']['message_id'],time.ctime(),flush=True)
 with open(base/'summary.csv','w',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=z.keys());w.writeheader()
  for j in range(1,i+1):w.writerow(json.loads((base/f'{j:02d}'/'verified.json').read_text()))
