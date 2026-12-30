from pathlib import Path
import json,os
from stand_paths import MODELS, STAND_LIBRARY

def plan(seed,model=None):
 d=MODELS
 db=json.loads(STAND_LIBRARY.read_bytes())
 assert db['source']['scene']=='ZHEC.blend'
 if model=='B757-200F':
  j=db['stands']['307'];layout=db['layouts'][j['layout_id']]
  assert 'B757-200' in layout['stop_lines'][1]['aircraft'].split()
  return dict(airport='ZHEC',role='cargo',stand='307',apron=3,face=j['face'],model=model,source='EHU 307 | B757-200F',target_bar=2,seed=seed,layout=layout,placement=json.loads((d/'placements.json').read_text())['307'],turn=json.loads((d/'turn307.json').read_text()))
 return dict(airport='ZHEC',role='passenger',stand='105',model='A320-200',source='EHU 105 | A320-200',target_bar=2,seed=seed,layout=db['layouts'][db['stands']['105']['layout_id']],placement=json.loads((d/'placements.json').read_text())['105'],turn=json.loads((d/'turn105.json').read_text()))
if __name__=='__main__':
 root=Path(os.environ["RUNROOT"]);root.mkdir(exist_ok=True)
 (root/'locked.json').write_text(json.dumps({'01':plan(261224105)}))
