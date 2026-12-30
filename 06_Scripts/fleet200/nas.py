from share import Share,path
from pathlib import Path
from contextlib import contextmanager
import sys,os,hashlib,io,json,re,shutil,subprocess as sp,threading
from urllib.parse import unquote
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'store'))
from layout import digest
from catalog import catalog
from verify import Links
B='Fleet200_20261223'
RAMROOT=Path('/dev/shm')/('VDGS-'+B)
DEST=Path.home()/'MQ/VDGS/ZBAA'
R=Path('Reg')/B
Q=R/'QA'
def guardmq():
 mounts=Path('/proc/self/mounts').read_text().splitlines()
 assert any(l.startswith(f'mq.internal:/volume1/MQ {DEST.parents[1]} nfs') for l in mounts)
 assert any(l.startswith('tmpfs /dev/shm tmpfs ') for l in mounts)
 RAMROOT.mkdir(exist_ok=True,mode=0o700)
@contextmanager
def share():
 guardmq()
 s=Share()
 try:
  assert s.stat(Q/'locked.json')
  yield s
 finally:s.close()
def get(s,p):return b''.join(s.read(p))
def send(s,p,d,update=True):
 if not isinstance(d,bytes):d=(d if isinstance(d,str) else json.dumps(d,ensure_ascii=False,indent=2)).encode()
 s.put(p,io.BytesIO(d),digest(d),update)
def upload(i,t):
 guardmq()
 v=json.loads((t/'Reg/verified.json').read_text())
 assert i==v['id'] and v['rays']==v['matched']
 checks={}
 files={}
 for h,n in (l.split() for l in (t/'Reg/QA/source.sha256').read_text().splitlines()):
  src,=t.glob('*/'+n)
  assert digest(src)==h
  checks[Path(src.parent.name)/B/i/n]=h
 assert len(checks)==7
 (t/'Reg/SHA256SUMS').write_text(''.join(f'{h}  {k}\n' for k,h in checks.items()))
 with share() as s:
  plan=json.loads(get(s,Q/'locked.json'))[i]
  z=json.loads((t/'GT/gt.json').read_text())
  assert z['seed']==plan['seed'] and z['model']==v['model']==plan['model'] and z['stand']==v['stand']==plan['stand']
  assert (t/'Reg/QA/checks.json').is_file() and (t/'Reg/OT128.pcap').stat().st_size==712800024
  for src in sorted(t.rglob('*'),key=lambda f:f.name=='verified.json'):
   if not src.is_file():continue
   cat,*rel=src.relative_to(t).parts
   assert cat in ['Cal','Reg','GT']
   p=Path(cat)/B/i/Path(*rel)
   h=digest(src)
   if s.stat(p):
    if s.sha(p)!=h:raise ValueError('existing content conflict '+str(p))
   else:
    with src.open('rb') as stream:s.put(p,stream,h)
   files[str(p)]=h
  send(s,Q/f'case-{i}.json',files,False)
  print('MQ verified',i,len(files),flush=True)
def update_index(s):
 batches={};available=set()
 # Preserve all published batches, including any added since the service started.
 old=get(s,'index.md').decode()
 oldhtml=get(s,'index.html').decode()
 names=set(re.findall(r'\]\(Reg/([A-Za-z0-9_-]+)/files.sha256\)',old))
 assert {'Blind10','Blind10B','Fleet30','Pilot_A380_G518'}<=names,names
 for name in names|{B}:
  sub=Path('Reg')/name
  batches[name]=json.loads(get(s,sub/'cases.json'))
  available.add(str(sub/'files.sha256'))
  for l in get(s,sub/'files.sha256').decode().splitlines():available.add(l.split('  ',1)[1])
 catalog(batches,available,base=RAMROOT,write=False)
 html=(RAMROOT/'index.html').read_text()
 md=(RAMROOT/'index.md').read_text()
 # Keep existing manual entries for keyframes, stand views and future reviews.
 additions=[line for line in old.splitlines() if line.startswith('[') and line not in md and not re.search(r'/files.sha256',line)]
 insert='<p class="note">'
 notes=[line for line in oldhtml.splitlines() if line.startswith(insert) and '<a href=' in line and line not in html]
 md=md.replace('- [Cal/]', ''.join(line+'\n\n' for line in additions)+'- [Cal/]',1)
 html=html.replace(insert,''.join(line+'\n' for line in notes)+insert,1)
 for name,txt in [('index.md',md),('index.html',html)]:(RAMROOT/name).write_text(txt)
 links=Links();links.feed(html)
 before=Links();before.feed(oldhtml)
 assert set(before.links)<=set(links.links),'previous links missing'
 assert set(re.findall(r'\]\(([^)]+)\)',old))<=set(re.findall(r'\]\(([^)]+)\)',md))
 paths=set(links.links+re.findall(r'\]\(([^)]+)\)',md))
 for l in paths:
  p=unquote(l).rstrip('/')
  assert s.stat(p),p
 assert get(s,'index.html').decode()==oldhtml and get(s,'index.md').decode()==old,'concurrent index update'
 for f in ('index.md','index.html'):send(s,f,(RAMROOT/f).read_bytes())
 print('links verified',len(paths),flush=True)
if __name__=='__main__':
 i=sys.argv[1]
 upload(i,RAMROOT/'work'/i)
