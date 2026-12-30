"""Plan a batch without editing any inputs or exposing truth through the video tree."""
import csv,io,json,re,hashlib,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
E=ROOT/'08_Exports';Q=ROOT/'07_QA';CACHE=Q/'store/remote'
def digest(p):
 if isinstance(p,bytes):return hashlib.sha256(p).hexdigest()
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def csvdata(rows):
 s=io.StringIO();csv.writer(s).writerows(rows);return s.getvalue().encode('utf-8-sig')
def layout(batch):
 if not re.fullmatch('[a-zA-Z0-9_-]+',batch):raise ValueError(batch)
 d=E/batch;lab=d.with_name(batch+'_GT')
 src='Pilot518' if batch=='Pilot_A380_G518' else batch
 planned={};cases=[];checks={};aliases=[]
 def add(dest,p):
  dest=Path(dest)
  if dest in planned:
   if digest(planned[dest])!=digest(p):raise ValueError('source conflict '+str(dest))
   return
  planned[dest]=p
 if not lab.exists():lab=d
 single=(lab/'gt.json').is_file()
 dirs=[lab] if single else sorted(g.parent for g in lab.glob('*/gt.json'))
 if not dirs:raise ValueError('No GT in '+batch)
 for folder in dirs:
  key='' if single else folder.name
  if key and not key.isdecimal():raise ValueError(key)
  sub=Path(batch)/key;rg=Path('Reg')/sub;gt=Path('GT')/sub;cal=Path('Cal')/sub
  meta=json.loads((folder/'gt.json').read_text())
  if len(meta['frames'])!=900 or len(meta['stop_lines'])!=6:raise ValueError(sub)
  names={'gt.json':gt/'gt.json','rgb.mp4':cal/'rgb.mp4','lidar.mp4':cal/'lidar.mp4','OT128.pcap':rg/'OT128.pcap','angles.csv':rg/'angles.csv','fire.csv':rg/'fire.csv'}
  linefile='G518_lines.csv' if batch=='Pilot_A380_G518' else 'lines.csv'
  names[linefile]=gt/linefile
  for f in set([folder,d/key]):
   for p in sorted(f.iterdir()):
    if not p.is_file() or p.name=='local.ok':continue
    if p.name in names:
     if p.suffix!='.pcap':add(names[p.name],p)
    elif p.suffix=='.mp4':
     tag='rgb.mp4' if 'rgb' in p.name else 'lidar.mp4'
     if digest(p)!=digest(d/key/tag):raise ValueError('Non-identical video '+str(p))
     aliases.append([str(p.relative_to(ROOT)),names[tag],digest(p)])
    elif p.name=='SHA256SUMS':add(rg/'QA/source.sha256',p)
    elif p.name.endswith('.receipt.json'):add(rg/'QA'/p.name,p)
    else:add(rg/p.name,p)
  for b in [Q/src/key,CACHE/'07_QA'/src/key]:
   if b.is_dir():
    for p in sorted(b.iterdir()):
     if not p.is_file() or p.suffix in ['.pid','.exit','.npz','.npy','.ok','.pcap'] or p.name.startswith('segment'):continue
     if p.suffix=='.mp4':
      tag='rgb.mp4' if 'rgb' in p.name else 'lidar.mp4'
      if digest(p)!=digest(d/key/tag):raise ValueError(str(p))
      aliases.append([str(p.relative_to(ROOT)),names[tag],digest(p)])
     elif p.name not in ['params.json','gt.json','ready']:
      add(rg/'QA'/p.name,p)
  if rg/'QA/source.sha256' not in planned:add(rg/'QA/source.sha256',CACHE/'08_Exports'/sub/'SHA256SUMS')
  entries=[]
  for l in planned[rg/'QA/source.sha256'].read_text().splitlines():
   h,name=l.split();dest=names[name]
   if name!='OT128.pcap' and digest(planned[dest])!=h:raise ValueError('Checksum '+str(dest))
   checks[dest]=h;entries.append(f'{h}  {dest}\n')
  if not all(k in checks for k in names.values() if k!=gt/linefile):raise ValueError('Incomplete '+str(sub))
  if gt/linefile not in checks:
   checks[gt/linefile]=digest(planned[gt/linefile]);entries.append(f'{checks[gt/linefile]}  {gt/linefile}\n')
  add(rg/'SHA256SUMS',''.join(entries).encode())
  rays=list(csv.DictReader(planned[rg/'QA/rays.csv'].open()))
  if rg/'verified.json' in planned:
   v=json.loads(planned[rg/'verified.json'].read_text())
   if not (v['frames']==900 and v['rays']==v['matched']==len(rays) and v['stand']==meta['stand'] and v['model']==meta['model']):raise ValueError(str(sub))
  cases.append(dict(batch=batch,id=key,stand=meta['stand'],model=meta['model'],seed=meta.get('seed'),linefile=linefile,rays=len(rays)))
 if not single:
  for f in set([d,lab]):
   for p in sorted(f.iterdir()):
    if not p.is_file():continue
    if p.name in ['GroundTruth.zip','fleet.csv','lines_all.csv']:add(Path('GT')/batch/p.name,p)
    elif p.name=='Fleet30_Replay.zip':add(Path('GT')/batch/'Archive'/p.name,p)
    elif p.name=='index.html':
     t=p.read_text()
     for m in ['rgb.mp4','lidar.mp4','gt.json','lines.csv']:
      k='Cal' if m.endswith('mp4') else 'GT'
      t=t.replace("base+'"+m+"'","'../../"+k+"/"+batch+"/'+base+'"+m+"'")
     for m in ['GroundTruth.zip','fleet.csv']:
      t=t.replace('href="'+m+'"','href="../../GT/'+batch+'/'+m+'"')
     add(Path('Reg')/batch/p.name,t.encode())
    elif p.name=='README.md':
     t='> 旧版回放说明。现行目录与分组链接请看 [共享盘索引](../../index.md)。视频、PCAP 和真值已分别放入 Cal、Reg 和 GT。\n\n'+p.read_text()
     add(Path('Reg')/batch/p.name,t.encode())
    else:add(Path('Reg')/batch/p.name,p)
  for b in [Q/src,CACHE/'07_QA'/src]:
   if b.is_dir():
    for p in b.iterdir():
     if not p.is_file() or p.suffix in ['.pid','.exit']:continue
     if p.name=='receipts.csv':add(Path('Reg')/batch/p.name,p)
     else:add(Path('Reg')/batch/'QA'/p.name,p)
  review=ROOT/batch.replace('Blind','Validation')
  if batch.startswith('Blind') and review.is_dir():
   for p in review.iterdir():
    if p.is_file() and (p.name=='protocol.md' or p.name.startswith(batch+'-') and p.suffix in ['.pdf','.md','.html','.zip','.csv']):add(Path('Reg')/batch/'Validation'/p.name,p)
  if (d/'stands.json').exists():
   if json.loads((d/'stands.json').read_text())!={c['id']:c['stand'] for c in cases}:raise ValueError('Stand mismatch')
 if aliases:add(Path('Reg')/batch/'video_names.csv',csvdata([['原文件名','正式视频相对路径','SHA256']]+aliases))
 if batch=='Fleet30':
  for p in (Q/batch/'superseded').glob('*.mp4'):add(Path('Cal')/'Archive'/'Fleet30'/p.name,p)
 if batch=='Pilot_A380_G518' and (ROOT/'lidar.mp4').exists():add(Path('Cal')/'Archive'/'early_preview'/'lidar.mp4',ROOT/'lidar.mp4')
 return planned,cases,checks
if __name__=='__main__':
 import sys
 for b in sys.argv[1:]:
  p,c,h=layout(b)
  print(b,len(p),len(c),len(h),len([i for i in p if i.suffix=='.mp4']))
