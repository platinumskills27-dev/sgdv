from PIL import Image,ImageDraw
import glob,sys
fs=sorted(glob.glob(sys.argv[1]+'/*.jpg'))
out=Image.new('RGB',(640,180*((len(fs)+1)//2)))
for j,f in enumerate(fs):
 im=Image.open(f).resize((320,180))
 ImageDraw.Draw(im).text((5,5),f[-8:],stroke_width=1,stroke_fill='black')
 out.paste(im,(j%2*320,j//2*180))
out.save('/tmp/pek-grid.jpg')
