from delivery import *
import tempfile
ff=next((V/'02_Tools/tour-env/lib').glob('python*/site-packages/imageio_ffmpeg/binaries/ffmpeg-linux*'))
def check(src,out=None):
 args=[str(ff),'-loglevel','info','-nostdin','-xerror','-threads','3','-i',str(src),'-progress','pipe:1','-an','-vf','showinfo=checksum=0']
 if out:
  args[-1]+=',scale=-2:720:flags=lanczos,setsar=1,pad=1280:720:(ow-iw)/2:0:black'
  args+=['-c:v','libx264','-threads','4','-preset','veryfast','-crf','17','-pix_fmt','yuv420p','-movflags','+faststart',str(out)]
 else:args+=['-f','null','-']
 proc=sp.run(args,capture_output=True,text=True)
 if proc.returncode:raise RuntimeError(proc.stderr[-1024:])
 pts=re.findall(r' n:\s*(\d+)\s+pts:\s*\d+\s+pts_time:([.0-9]+)',proc.stderr)
 assert pts==[(str(k),format(k/10,'g')) for k in range(900)],(len(pts),pts[:2],pts[-2:])
 assert 'Duration: 00:01:30.00' in proc.stderr and '10 fps' in proc.stderr
 assert ('4096x3000' if out else '1280x720') in proc.stderr
 status=dict(line.split('=',1) for line in proc.stdout.splitlines() if '=' in line)
 assert status['progress']=='end' and int(status['frame'])==900 and (out is not None or int(status['out_time_us'])==90000000),status
 return dict(frames=900,duration_s=90)
def preview(i):
 guard(M)
 p=Path('Cal')/B/i
 qa=M/'Reg'/B/'QA'
 if (qa/f'video-{i}.json').exists():return
 start=time.monotonic()
 while not (qa/f'ingest-{i}.json').is_file():
  if time.monotonic()-start>1500:raise TimeoutError(i)
  time.sleep(3)
 files=get(qa/f'ingest-{i}.json')
 with tempfile.TemporaryDirectory(dir='/dev/shm',prefix=B+'-preview-') as tmp:
  t=Path(tmp);out=t/'rgb_720p.mp4'
  for name in ('rgb.mp4','lidar.mp4'):
   (t/name).write_bytes((M/p/name).read_bytes())
   assert digest(t/name)==files[str(p/name)]
  details={'rgb':check(t/'rgb.mp4',out),'lidar':check(t/'lidar.mp4'),'rgb_720p':check(out)}
  h=digest(out);s=Share()
  try:put_file(M,p/out.name,out,h,s)
  finally:s.close()
  write(qa/f'video-{i}.json',dict(id=i,decode=details,preview={str(p/out.name):h},verified=now()))
  print(now(),'decoded',i,out.stat().st_size,flush=True)
if __name__=='__main__':
 for i in get(A/'planned.json'):preview(i)
