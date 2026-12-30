from index import *
import posixpath,statistics
def run():
 mids=set();trajectories=set();seeds=set();distances=[];angles=[];drifts=[];size=mapped=points=rays=0
 assert digest(A/'handoff.json')==digest(V/'Calibration/src/trial/count_only_20261224_1954/delivery/ZHEC_346_OT128_short_4096x3000.json')
 for R,lo,hi in [(D,1,50),(M,51,250)]:
  guard(R);reg=R/'Reg'/B;gt=R/'GT'/B;q=reg/'QA'
  assert (reg/'files.sha256').is_file()
  assert digest(gt/'handoff.json')==digest(A/'handoff.json')
  manifest={s[66:]:s[:64] for s in (reg/'files.sha256').read_text().splitlines()}
  ids=[f'{k:03}' for k in range(lo,hi+1)]
  rows=get(reg/'cases.json')
  assert [r['id'] for r in rows]==ids and get(reg/'stands.json')==dict.fromkeys(ids,'346')
  assert all((B+'/index.html') in (R/f'index.{ext}').read_text() for ext in ('html','md'))
  links=re.findall('href="([^"]+)"',(reg/'index.html').read_text())
  assert len(links)==4+len(rows)*12,len(links)
  for name in links:
   rel=posixpath.normpath('Reg/'+B+'/'+name)
   assert rel in manifest,rel
  for p in [reg/'README.md',reg/'cases.json',reg/'inventory.csv',reg/'index.html',reg/'stands.json',reg/'status.json',gt/'handoff.json',gt/'estimation_errors.csv',q/'complete.json',q/'progress.json']:
   assert manifest[str(p.relative_to(R))]==digest(p),p
  poses=list(csv.DictReader(io.StringIO((gt/'estimation_errors.csv').read_text())))
  assert [r['id'] for r in poses]==ids
  distances.extend(float(v['position_norm_m']) for v in poses)
  angles.extend(float(v['rotation_deg']) for v in poses)
  for row in rows:
   i=row['id'];a=get(q/f'audit-{i}.json');v=get(q/f'case-{i}.json')
   assert a['id']==i and a['mapped']==row['mapped'] and a['rays']==row['rays']==384
   assert row['seed']==261224600+int(i) and row['frames']==900 and row['model']=='B757-200F' and row['stand']=='346'
   assert len(a['receipts'])==1+2*(int(i)%10==0)
   assert all(manifest[k]==h for k,h in a['sha256'].items()) and all(manifest[k]==h for k,h in v.items())
   mids.update(a['receipts']);trajectories.add(a['trajectory_sha256']);seeds.add(row['seed']);drifts.append(row['drift_m'])
   size+=a['byte_count'];mapped+=a['mapped'];points+=a['points'];rays+=a['rays']
  print(R,len(rows),'groups',len(links),'links',len(manifest),'hashed files',flush=True)
 assert len(mids)==300 and len(seeds)==len(trajectories)==250
 print('receipts',len(mids),'trajectories',len(trajectories),'bytes',size,'mapped',mapped,'points',points,'rays',rays)
 for label,values in [('distance_m',distances),('angle_deg',angles),('max_drift_m',drifts)]:
  print(label,'min',min(values),'median',statistics.median(values),'p95',sorted(values)[237],'max',max(values))
if __name__=='__main__':run()
