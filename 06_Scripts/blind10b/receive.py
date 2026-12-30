import subprocess as sp,time,os,json,hashlib,tarfile,io,shutil
from pathlib import Path
root=Path.home()/'mingqi_workspace/VDGS'
out=root/'08_Exports/Blind10B';gt=out.with_name('Blind10B_GT')
qa=root/'07_QA/Blind10B';target=__import__('os').environ['VDGS_FEISHU_USER_ID']
locked=json.load(open(qa/'locked.json'))
files=['rgb.mp4','lidar.mp4','gt.json','lines.csv','verified.json','angles.csv','fire.csv','SHA256SUMS','rgb.png','lidar.png']
for n in range(1,11):
 i=f'{n:02d}';audit=qa/i;labels=gt/i
 for d in [audit,labels]:d.mkdir(parents=True,exist_ok=True)
 os.chdir(audit)
 if not (out/i).exists():
  while True:
   cmd=f'cd ~/mingqi_workspace/VDGS && test -s 08_Exports/Blind10B/{i}/rgb.mp4 && cd 07_QA/Blind10B/work/{i} && tar cf - ' + ' '.join(files)
   res=sp.run(['wellocean',cmd],capture_output=True)
   if res.returncode==0:break
   time.sleep(12)
  tmp=audit/'staging';tmp.mkdir(exist_ok=True)
  with tarfile.open(fileobj=io.BytesIO(res.stdout)) as tar:
   for f in files:
    dest=tmp if f.endswith('.mp4') else audit if f.endswith('.png') else labels
    (dest/f).write_bytes(tar.extractfile(f).read())
  for line in (labels/'SHA256SUMS').read_text().splitlines():
   h,f=line.split()
   if f=='OT128.pcap':continue
   assert hashlib.sha256(((tmp if f.endswith('.mp4') else labels)/f).read_bytes()).hexdigest()==h
  tmp.rename(out/i)
  print('published',i,time.ctime(),flush=True)
 z=json.load(open(labels/'verified.json'))
 assert z['id']==i and z['model']==locked[i]['model'] and z['stand']==locked[i]['stand']
 for name in ['rgb','lidar']:
  receipt=audit/(name+'.receipt.json')
  if receipt.is_file() and json.load(open(receipt)).get('ok'):continue
  dest=f"Blind10B_{i}_{z['model']}_{z['stand']}_{name}.mp4"
  shutil.copyfile(out/i/(name+'.mp4'),dest)
  cmd=['lark-cli','im','+messages-send','--as','bot','--user-id',target,'--video',dest,'--video-cover',name+'.png','--idempotency-key',f'vdgs-blind10b-2612238-{i}-{name}']
  for trial in range(4):
   result=sp.run(cmd,capture_output=True)
   try:r=json.loads(result.stdout)
   except ValueError:r={'ok':False,'error':result.stderr.decode()[:240]}
   if r.get('ok') and r['data'].get('message_id'):
    receipt.with_suffix('.tmp').write_text(json.dumps(r));receipt.with_suffix('.tmp').rename(receipt)
    print('sent',i,name,r['data']['message_id'],time.ctime(),flush=True);break
   print('failed',i,name,r.get('error'));time.sleep(15)
  else:raise RuntimeError('Delivery failed '+i+' '+name)
