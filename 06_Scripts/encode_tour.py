import os,sys,wave,subprocess as sp
from pathlib import Path
import numpy as np,imageio_ffmpeg
from PIL import Image,ImageDraw,ImageFont,ImageEnhance
os.chdir(Path(__file__).resolve().parents[1])
base=Path('08_Exports/Tour')
names=['01_T1_T2','02_T3','03_Towers']
chapters=[[0,1],[2,3,4,5],[7,6]]
labels=[
('一号航站楼','T1','从陆侧正面绕行，观察两侧圆形候机区'),
('二号航站楼','T2','沿机坪一侧俯瞰，追踪两翼伸出的指廊'),
('地面交通中心','GTC','从环形道路上方进入，前方是航站楼的弧形屋面'),
('三号航站楼 C 区','T3C','绕至空侧，观察三翼交汇的屋顶与登机桥'),
('三号航站楼 D 区','T3D','沿长条形指廊转向，观察两侧停靠的飞机'),
('三号航站楼 E 区','T3E','沿弧形外缘飞行，俯瞰两翼的停机位'),
('三号航站楼旁塔台','T3','绕塔身向内推进，远处是 E 区与停机坪'),
('一号航站楼旁塔台','T1','对照塔身与身后的指廊，观察塔台高度')]
def music(sec,path,k):
 rate=44100
 t=np.arange(sec*rate)/rate
 y=np.zeros_like(t)
 for i in range(sec//2):
  notes=[[45,52,59,61],[42,49,56,57],[38,45,52,54],[40,47,54,59]][(i+k)%4]
  for j,n in enumerate(notes):
   u=np.maximum(0,t-i*2-j*.045)
   a=2*np.pi*440*2**((n-69)/12)*u
   y+=.055*(1-np.exp(-u*4))*np.exp(-u*.95)*(np.sin(a)+.36*np.sin(2.002*a))
  for j,n in enumerate([notes[2],notes[3],notes[1]]):
   u=np.maximum(0,t-i*2-[0,.75,1.5][j])
   a=2*np.pi*440*2**((n+12-69)/12)*u
   y+=.057*(1-np.exp(-u*80))*np.exp(-u*2.6)*(np.sin(a)+.17*np.sin(2*a))
 y*=np.clip((sec-t)*1.2,0,1)
 with wave.open(str(path),'wb') as w:
  w.setparams((1,2,rate,0,'NONE',''))
  w.writeframes((y*32000).astype('<i2').tobytes())
def font(size,bold=False):
 return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-'+('Bold' if bold else 'Regular')+'.ttc',size,index=2)
title,body,tag,code=font(39,True),font(23),font(18,True),font(26,True)
teal='#66F3DB'
shade=Image.new('RGBA',(1280,720))
d=ImageDraw.Draw(shade)
for y in range(720):
 alpha=int(230*max(0,(y-453)/267)**1.4+110*max(0,1-y/110)**2)
 d.line((0,y,1280,y),fill=(1,14,29,alpha))
def encode(k):
 name=base/names[k]
 shots=chapters[k]
 audio=Path(f'07_QA/Tour/{k}.wav')
 music(len(shots)*4,audio,k)
 proc=sp.Popen([imageio_ffmpeg.get_ffmpeg_exe(),'-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1280x720','-r','20','-i','-','-i',str(audio),'-c:v','libx264','-threads','3','-preset','fast','-crf','17','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart',str(name)+'.mp4'],stdin=sp.PIPE)
 for idx,i in enumerate(shots):
  titletext,idtext,desc=labels[i]
  layer=shade.copy()
  d=ImageDraw.Draw(layer)
  d.rounded_rectangle((46,35,371,80),radius=7,fill=(3,22,39,221))
  d.text((61,55),'PEK',font=code,anchor='lm',fill=teal)
  d.text((133,56),'北京首都国际机场    /    3D 导览',font=tag,anchor='lm',fill='white')
  d.rounded_rectangle((1133,35,1234,80),radius=7,fill=(3,22,39,221))
  d.text((1183,55),idtext,font=code,fill=teal,anchor='mm')
  d.rectangle((49,572,54,657),fill=teal)
  d.text((75,591),titletext,font=title,fill='white',anchor='lm',stroke_width=1,stroke_fill=(10,24,35,170))
  d.text((76,642),desc,font=body,fill='white',anchor='lm')
  d.text((1226,636),f'{idx+1:02}   /   {len(shots):02}',font=tag,anchor='rm',fill='white')
  for j in range(80):
   im=Image.open(f'07_QA/Tour/clean/{80*i+j+1:04}.jpg').convert('RGB')
   im=ImageEnhance.Color(im).enhance(1.15)
   im=ImageEnhance.Contrast(im).enhance(1.06)
   im.paste(layer,(0,0),layer)
   dr=ImageDraw.Draw(im)
   w=1184/len(shots)
   for m in range(len(shots)):
    x=48+m*w
    dr.rectangle((x,683,x+w-7,686),'#647483')
    if m<=idx:dr.rectangle((x,683,x+(w-7)*(1 if m<idx else (j+1)/80),686),teal)
   if idx==0 and j==32:im.save(str(name)+'.jpg',quality=95)
   proc.stdin.write(im.tobytes())
 proc.stdin.close()
 assert proc.wait()==0
for k in sys.argv[1:]:encode(int(k))
