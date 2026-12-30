from PIL import Image,ImageDraw
from pathlib import Path
import json
base=Path('08_Exports/Fleet30')
sheet=Image.new('RGB',(1250,6*169),'#0b1722');d=ImageDraw.Draw(sheet)
for n in range(30):
 i='%02d'%(n+1);folder=base/i
 if not (folder/'rgb.png').exists():continue
 x=(n%5)*250+5;y=(n//5)*169+4
 m=json.load(open(folder/'verified.json'))
 sheet.paste(Image.open(folder/'rgb.png').resize((240,135)),(x,y))
 d.text((x+3,y+140),i+'   '+m['model']+'    '+m['stand'],fill='#e0f9fd',font_size=14)
sheet.save(base/'overview.jpg',quality=94)
