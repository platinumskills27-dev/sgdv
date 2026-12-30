"""Check published relative links, source manifests, case counts and content hashes."""
import csv,json,sys,re,hashlib
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import unquote,urlsplit
from collections import Counter
from layout import digest
from pcap import guard,BASE
def require(test,detail):
 if not test:raise RuntimeError(detail)
def manifest(path):
 records={}
 for line in path.read_text().splitlines():
  h,p=line.split('  ',1);p=Path(p)
  require(p not in records and not p.is_absolute() and '..' not in p.parts and re.fullmatch('[a-f0-9]{64}',h),line)
  records[p]=h
 return records
class Links(HTMLParser):
 def __init__(self):super().__init__();self.links=[]
 def handle_starttag(self,tag,attrs):
  if tag=='a' and 'href' in dict(attrs):self.links.append(dict(attrs)['href'])
def verify_index():
 links=Links();links.feed((BASE/'index.html').read_text())
 md=re.findall(r'\]\(([^)]+)\)',(BASE/'index.md').read_text())
 for l in set(links.links+md):
  p=unquote(urlsplit(l).path);rel=Path(p)
  require(not rel.is_absolute() and '..' not in rel.parts and (BASE/rel).exists(),l)
 return len(links.links),len(md)
def review(name,proof=None):
 reg=BASE/'Reg'/name
 data=json.loads((reg/'cases.json').read_text())
 marked=manifest(reg/'files.sha256')
 types=Counter()
 for p,h in marked.items():
  f=BASE/p
  require(f.is_file() and not f.is_symlink(),str(f))
  if p.suffix=='.pcap' and proof is not None:
   require(f.stat().st_size==712800024 and proof.get(str(p))==h,p)
  else:require(digest(f)==h,p)
  types[p.parts[0]]+=1
 for c in data:
  sub=Path(name)/c['id'];r=Path('Reg')/sub;v=Path('Cal')/sub;g=Path('GT')/sub
  item=manifest(BASE/r/'SHA256SUMS')
  expected={v/'rgb.mp4',v/'lidar.mp4',g/'gt.json',g/c['linefile'],r/'OT128.pcap',r/'angles.csv',r/'fire.csv'}
  require(set(item)==expected and all(marked[p]==item[p] for p in item),r)
  require(all(p.suffix=='.mp4' for p in (BASE/v).iterdir() if p.is_file()),v)
  z=json.loads((BASE/g/'gt.json').read_text())
  require(z['model']==c['model'] and z['stand']==c['stand'] and len(z['frames'])==900 and len(z['stop_lines'])==6,g)
  ray=BASE/r/'QA/rays.csv'
  with ray.open() as f:require(len(list(csv.DictReader(f)))==c['rays']>0,ray)
  require(c['batch']==name,name)
 print(name,len(data),len(marked),types,flush=True)
 return len(data)
if __name__=='__main__':
 guard()
 total=sum(review(p.parent.name) for p in sorted((BASE/'Reg').glob('*/cases.json')))
 print('verified cases',total,'links',verify_index())
