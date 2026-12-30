import os,json,zipfile
from pathlib import Path
from PIL import Image
import sys
from stand_paths import CALIBRATION, STAND_DIR
sys.path.insert(0,str(CALIBRATION))
from tests.manual_presets import build, checksums, outputs
src=STAND_DIR
L=Path(os.environ.get('L') or src)
j=json.loads((L/'stand_library.json').read_text());ref=json.loads((src/'stand_library.json').read_text())
def one(d):return next(iter(d.values()))
def types(d):return {k:type(v) for k,v in d.items()}
assert types(ref)==types(j) and types(ref['source'])==types(j['source']) and j['version']==ref['version']==2
count=0
for g,r in j['stands'].items():
 assert types(r)==types(one(ref['stands']))
 t=j['layouts'][r['layout_id']];assert types(t)==types(one(ref['layouts']))
 curve=t['stop_lines'];count+=len(curve)
 for i,b in enumerate(curve):
  assert types(b)==types(one(ref['layouts'])['stop_lines'][0]) and b['id']==i+1 and b['aircraft']
  assert b['y_range_m'][0]<0<b['y_range_m'][1]
  assert (not i and b['x_m']==0) or b['x_m']>curve[i-1]['x_m']
 with Image.open(L/'StandViews'/(g+'.png')) as im:
  assert im.size==(854,480);im.verify()
assert count==523 and len(j['stands'])==151 and len(j['layouts'])==20
print('v2 / all keys and types checked',count)
# Share the same offline pages and airport metadata as the calibration tools.
if L.samefile(src):
 # Package the checked local files without rewriting the master library.
 for name,content in outputs('ZHEC'):
  if (L/name).read_text()!=content:raise ValueError(f'Stale offline file: {name}')
 if (L/'SHA256SUMS').read_text()!=checksums(L):raise ValueError('Stale library checksums')
else:
 (L/'README.md').write_bytes((src/'README.md').read_bytes())
 credits=Path(os.environ['Z'])/'reference/CREDITS.txt' if os.environ.get('Z') else src/'CREDITS.txt'
 (L/'CREDITS.txt').write_bytes(credits.read_bytes())
 build('ZHEC',L)
files=[L/row.split('  ',1)[1] for row in (L/'SHA256SUMS').read_text().splitlines()]
out=CALIBRATION/'tests/dist' if L.samefile(src) else L.parent
out.mkdir(exist_ok=True,parents=True)
zp=out/'ZHEC_StandLibrary_v2.zip'
with zipfile.ZipFile(zp,'w',compression=zipfile.ZIP_DEFLATED) as z:
 for f in [*files,L/'SHA256SUMS']:z.write(f,'ZHEC/'+str(f.relative_to(L)))
with zipfile.ZipFile(zp) as z:assert z.testzip() is None
print(zp,zp.stat().st_size,len(files)+1)
