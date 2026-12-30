from pathlib import Path
import os,csv,hashlib,shutil,json
qa=Path('07_QA/Blind10B');root=Path('08_Exports/Blind10B');labels=root.with_name('Blind10B_GT')
locks=json.loads((qa/'locked.json').read_text());stands=json.loads((root/'stands.json').read_text())
def publish(i):
 case=f'{i:02d}';src=qa/'work'/case
 gt=labels/case;gt.mkdir(exist_ok=True,parents=True)
 z=json.load(open(src/'gt.json'));lock=locks[case]
 assert z['seed']==lock['seed'] and z['stand']==stands[case]==lock['stand'] and z['model']==lock['model']
 assert z['base_gate']=='G'+lock['source_gate']
 for name in ['gt.json','lines.csv','angles.csv','fire.csv','SHA256SUMS','verified.json']:shutil.copyfile(src/name,gt/name)
 dest=root/case
 if dest.exists():return
 tmp=qa/(case+'_staged');tmp.mkdir(exist_ok=True)
 for name in ['rgb.mp4','lidar.mp4','OT128.pcap']:
  if not (tmp/name).exists():os.link(src/name,tmp/name)
 tmp.rename(dest)
 print('published',case,flush=True)
