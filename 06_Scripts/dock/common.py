import numpy as np,json,sys,os,time,subprocess,imageio_ffmpeg
from pathlib import Path
from PIL import Image
root=Path('08_Exports/Dock30')
def jobs():
 for f in sorted(root.glob('*_*'))[int(sys.argv[1])-1:int(sys.argv[2])]:
  yield f,json.load(open(f/'gt.json'))
def encoder(f):
 return subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1280x720','-r','10','-i','-','-c:v','libx264','-threads','3','-preset','veryfast','-crf','18','-pix_fmt','yuv420p','-movflags','+faststart',str(f)],stdin=subprocess.PIPE)
def rot(a):
 c,s=np.cos(a),np.sin(a)
 return np.array([[c,-s,0],[s,c,0],[0,0,1]],'f')
