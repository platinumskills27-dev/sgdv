from delivery import *
import tempfile
ff=next((V/'02_Tools/tour-env/lib').glob('*/site-packages/imageio_ffmpeg/binaries/ffmpeg-linux*'))
target=__import__('os').environ['VDGS_FEISHU_USER_ID']
chat=get(D/'Reg'/B/'QA/feishu-010-rgb.json')['data']['chat_id']
assert chat==__import__('os').environ['VDGS_FEISHU_CHAT_ID']
def check(res):
 assert res['ok'] and res['data']['chat_id']==chat and res['data']['message_id'].startswith('om_')
 return res['data']['message_id']
def send(i,name):
 R=root(i);q=R/'Reg'/B/'QA';reg=q.parent/i
 guard(R)
 path=q/f'feishu-{i}-{name}.json'
 if path.exists():return check(get(path))
 files=get(q/f'case-{i}.json')
 assert get(reg/'READY.json')['approved']
 with tempfile.TemporaryDirectory(dir='/tmp') as wd:
  dest=Path(wd)/f'ZHEC346_{i}_{name}.mp4'
  def fetch(src,to):
   if R==M:
    s=Share()
    try:
     with to.open('wb') as out:
      for b in s.read(src.relative_to(M)):out.write(b)
    finally:s.close()
   else:shutil.copyfile(src,to)
   assert digest(to)==files[str(src.relative_to(R))]
  src=R/'Cal'/B/i/(name+'.mp4')
  cover=Path(wd)/(name+'.png')
  fetch(reg/cover.name,cover)
  raw=Path(wd)/'native.mp4' if name=='rgb' else dest
  fetch(src,raw)
  if raw!=dest:
   sp.run([ff,'-v','error','-threads','3','-i',raw,'-an','-vf','scale=-2:720,setsar=1','-c:v','libx264','-crf','17','-preset','fast','-pix_fmt','yuv420p','-threads','3','-movflags','+faststart',dest],check=True)
  assert 0<dest.stat().st_size<30000000
  r=sp.run([ff,'-v','error','-xerror','-threads','3','-i',dest,'-progress','pipe:1','-f','null','-'],check=True,capture_output=True,text=True)
  assert 'frame=900\n' in r.stdout
  key=f'zhec346-20261224-{i}-{name}'
  sha=digest(dest)
  cmd=['lark-cli','im','+messages-send','--as','bot','--user-id',target,'--video',dest.name,'--video-cover',cover.name,'--idempotency-key',key]
  raw_receipt=A/f'.sent-{i}-{name}'
  if not raw_receipt.exists():
   p=sp.run(cmd,cwd=wd,capture_output=True,text=True,timeout=180)
   if p.returncode:raise RuntimeError((p.stderr+p.stdout)[-600:])
   raw_receipt.write_text(p.stdout)
  res=get(raw_receipt);mid=check(res)
  write(path,dict(ok=True,data=res['data'],sent_sha256=sha,key=key,source_sha256=files[str(src.relative_to(R))],file=dest.name,frames=900))
  assert check(get(path))==mid
  raw_receipt.unlink()
  print(now(),i,name,mid,flush=True)
  return mid
if __name__=='__main__':
 lock=open(A/'.report.lock','a')
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 seen=set()
 for k in range(10,251,10):
  i=f'{k:03}'
  while not (root(i)/'Reg'/B/i/'READY.json').exists():time.sleep(6)
  for name in ['rgb','lidar']:
   mid=send(i,name)
   assert mid not in seen
   seen.add(mid)
 assert len(seen)==50
 print(now(),'50 receipts confirmed')
