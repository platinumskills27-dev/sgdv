import sys,numpy as np,subprocess as sp,imageio_ffmpeg as ff,hashlib
from pathlib import Path
from PIL import Image
for k in sys.argv[1:]:
 p=next(Path('08_Exports/Tour').glob('0'+k+'*.mp4'))
 it=ff.read_frames(str(p))
 m=next(it)
 print(p,m)
 n=320 if k=='2' else 160
 assert m['fps']==20 and m['size']==(1280,720) and m['duration']==n/20
 a=set()
 out=Path('07_QA/Tour/qa'+k)
 out.mkdir(exist_ok=True)
 for i,b in enumerate(it):
  a.add(hashlib.md5(b).digest())
  if i%80 in [0,40,79]:
   im=Image.frombytes('RGB',(1280,720),b)
   im.save(out/f'{i:04}.jpg',quality=90)
 assert len(a)==n==i+1
 audio=sp.check_output([ff.get_ffmpeg_exe(),'-v','error','-i',str(p),'-f','s16le','-ac','1','-ar','44100','-'])
 assert np.std(np.frombuffer(audio,'<i2'))>200
 print('PASS',n)
