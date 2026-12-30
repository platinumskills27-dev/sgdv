from pathlib import Path
import json,hashlib,csv,zipfile,sys
base=Path('08_Exports/Fleet30')
final=int(sys.argv[1])
with zipfile.ZipFile(base/'GroundTruth.zip') as gt:
 assert gt.testzip() is None
 assert len([n for n in gt.namelist() if n.endswith('gt.json')])==30
 records=list(csv.DictReader(open(base/'fleet.csv',encoding='utf-8-sig')))
 mids=set();tracks=[];summaries=[]
 for k in range(1,final+1):
  i='%02d'%k;folder=base/i
  meta=json.load(open(folder/'gt.json'));check=json.load(open(folder/'verified.json'))
  assert check['id']==i and check['frames']==900 and check['rays']==check['matched']
  assert check['points']==int(records[k-1]['有效点数'])
  summaries.append(check)
  assert gt.read(i+'/gt.json')==(folder/'gt.json').read_bytes()
  assert len(list(csv.reader(open(folder/'lines.csv',encoding='utf-8-sig'))))==8
  assert len(meta['frames'])==900
  for line in (folder/'SHA256SUMS').read_text().splitlines():
   digest,name=line.split()
   if name.endswith('.pcap'):continue
   assert hashlib.sha256((folder/name).read_bytes()).hexdigest()==digest
   if not name.endswith('.mp4'):continue
   typ=name[:-4];revision=(i=='01' and typ=='lidar')
   filename=f"{i}_{check['model']}_{check['stand']}_{typ}"+('_遮挡修订版' if revision else '')+'.mp4'
   assert hashlib.sha256((folder/filename).read_bytes()).hexdigest()==digest
   receipt=json.load(open(folder/(typ+('.revised' if revision else '')+'.receipt.json')))
   assert receipt['ok'];mid=receipt['data']['message_id'];mids.add(mid)
   tracks.append((i,check['model'],check['stand'],filename,digest,mid))
 assert len(mids)==2*final
 print('verified',len(mids),'messages,',sum(z['rays'] for z in summaries),'rays,',sum(z['points'] for z in summaries),'points')
if final==30:
 with open(base/'receipts.csv','w',encoding='utf-8-sig') as f:
  w=csv.writer(f);w.writerow(['编号','机型','机位','正式视频','SHA256','飞书回执']);w.writerows(tracks)
 with open(base/'summary.csv','w',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=summaries[0].keys());w.writeheader();w.writerows(summaries)
 for k in range(1,31):
  for name in ['rgb0.jpg','lidar0.png']:
   assert (base/('%02d'%k)/name).stat().st_size>1000
