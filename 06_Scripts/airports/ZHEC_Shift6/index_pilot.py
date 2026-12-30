from pathlib import Path
from uuid import uuid4
import os,re
z=Path.home()/'MQ/VDGS/ZHEC'
b='ZHEC_Shift6_20261228'
q=z/'Reg'/b
assert len((q/'files.sha256').read_text().splitlines())>=53
for link in re.findall(r'(?:href|src|poster)="([^"]+)"',(q/'index.html').read_text()):
 assert (q/link).is_file(),link
label='ZHEC · 346 机位 · B757-200F · 设备后移 6 米前后对比 · 2026-12-28'
for root in (z,z.parent):
 link=os.path.relpath(q/'index.html',root)
 for ext in ('md','html'):
  p=root/('index.'+ext)
  data=p.read_text()
  if link in data:continue
  if ext=='md':new=data.rstrip()+'\n- ['+label+']('+link+')\n'
  else:
   end='</html>' if root==z else '</main>'
   assert end in data
   new=data.replace(end,f'<a class="batch" href="{link}">{label}</a>'+end,1)
  temp=p.with_name('.'+uuid4().hex+'.part')
  temp.write_text(new)
  assert temp.read_text()==new and p.read_text()==data
  os.replace(temp,p)
  assert p.read_text()==new
  print(p)
