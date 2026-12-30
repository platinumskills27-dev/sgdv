import hashlib,zipfile,tempfile,re,stat,shutil
from pathlib import Path
d=Path.home()/'Downloads'
q=Path('07_QA/Ubuntu')
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
m={s[66:]:s[:64] for s in (d/'PEK_Fleet_Packing_List.txt').read_text('utf-8-sig').splitlines() if re.match('^[a-f0-9]{64}  ',s)}
assert len(m)==53
(q/'files.sha256').write_text(''.join(f'{v}  {k}\n' for k,v in m.items()))
packs=[(d/'PEK_Fleet_81_Core_27.zip',1334516997,29,'0117c0fa89324ec80fe807528b582ccf5004e76b0f7407e1718bdc7e48fb9f7d'),(d/'PEK_Fleet_Extra_24.zip',1059556650,24,'1709b130af83136603a887eb28b02c80d1de5b131379f44c38591f3c58557a96')]
for p,size,n,h in packs:
 assert p.stat().st_size==size and sha(p)==h
 print(p,size,h,flush=True)
with tempfile.TemporaryDirectory(dir='.') as t:
 for p,size,n,h in packs:
  with zipfile.ZipFile(p) as z:
   assert len(z.infolist())==n
   for i in z.infolist():
    k=i.filename
    assert k in m and not Path(k).is_absolute() and '..' not in Path(k).parts and '\\' not in k and not stat.S_ISLNK(i.external_attr>>16)
    a=Path(t)/k
    a.parent.mkdir(parents=True,exist_ok=True)
    with z.open(i) as f,a.open('xb') as out:shutil.copyfileobj(f,out)
    assert sha(a)==m[k],k
   print(n,'CRC SHA OK',flush=True)
 for k in m:
  a=Path(k)
  if a.exists():
   if sha(a)==m[k]:continue
   a=q/'conflicts'/k
   print('Conflict',a)
   a.parent.mkdir(parents=True,exist_ok=True)
  assert not a.exists()
  (Path(t)/k).rename(a)
