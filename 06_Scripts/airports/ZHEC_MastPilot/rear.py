import numpy as np, cv2, imageio_ffmpeg,subprocess
from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
p=Path('/dev/shm/ZHEC_MastPilot_20261228')
g=np.load(p/'rear.npz');a,b=g['old'],g['new']
print(a.shape,b.shape,[(np.sum((d>0)&(d<500),1).min(),np.sum((d>0)&(d<500),1).max()) for d in (a,b)],flush=True)
im=Image.new('RGB',(1280,720),'#0c2332');draw=ImageDraw.Draw(im)
def txt(x,y,s,n=20,c='#e8f4f8',bold=False):
 f=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-'+('Bold' if bold else 'Regular')+'.ttc',n,index=2)
 draw.text((x,y),s,fill=c,font=f,anchor='lm')
txt(36,46,'雷达正后方  ·  支架调整前后',32,bold=True)
txt(38,91,'鄂州花湖  /  346 机位      同一靠泊轨迹      PCAP 逐帧回放      水平方向 ±32°',19,'#91b8cb')
for j,(label,sub) in enumerate([('原支架','近距离横臂遮挡，中央出现空白'),('新支架','横臂下移，立杆和顶盖产生有效回波')]):
 l=36+j*620
 txt(l,150,label,25,'#fff',True)
 txt(l,192,sub,19,'#bed5e0')
 draw.rectangle((l,226,l+588,575),fill='#06141f')
 for i in range(-3,4):
  x=l+294+92*i
  draw.line((x,226,x,575),fill='#1d3442')
  txt(x-15,599,str(i*10)+'°',15,'#93b7c7')
 for i in range(-1,3):draw.line((l,446-92*i,l+588,446-92*i),fill='#1d3442')
txt(36,663,'●   距离小于 2 米',20,'#ffb24a')
txt(278,663,'●   距离 2 米及以上',20,'#6ddbd5')
txt(603,663,'空白表示没有有效回波。两侧均按角度展开。',19,'#bdd6e2')
base=np.array(im)
x=np.rint(330+g['x']*9.15).astype(int)
y=np.rint(446-g['y']*9.15).astype(int)
cmd=[imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1280x720','-r','10','-i','-','-c:v','libx264','-preset','veryfast','-crf','15','-pix_fmt','yuv420p','-movflags','+faststart',str(p/'rear_comparison.mp4')]
with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
 for k in range(900):
  frame=base.copy()
  for j,d in enumerate((a[k],b[k])):
   idx=d>0
   u=x[idx]+620*j;v=y[idx];z=d[idx]
   colors=np.where((z<500)[:,None],[255,178,74],[104,226,212]).astype(np.uint8)
   frame[v,u]=colors
   frame[v+1,u]=colors
  cv2.putText(frame,f'{k/10:04.1f} s  /  90 s',(996,70),cv2.FONT_HERSHEY_SIMPLEX,.84,(215,233,240),2,cv2.LINE_AA)
  if k==450:Image.fromarray(frame).save(p/'rear.png')
  proc.stdin.write(frame.tobytes())
 proc.stdin.close()
 assert proc.wait()==0
