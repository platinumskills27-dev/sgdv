from common import *
from PIL import ImageDraw
img=Image.new('RGB',(960,8*135));draw=ImageDraw.Draw(img)
for i,(f,z) in enumerate(jobs()):
 file=f/'rgb899.png'
 if file.exists():
  x=i%4*240;y=i//4*135;img.paste(Image.open(file).resize((240,135)),(x,y));draw.text((x+2,y+1),f.name,fill='black')
img.save('/tmp/contact.png')
