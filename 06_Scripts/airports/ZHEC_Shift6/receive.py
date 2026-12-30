import delivery as d
from pathlib import Path
import shutil,subprocess
r=Path(d.ram)
orig=d.put_file
def put(R,p,src,h,s):
 if not getattr(put,'checked',False):
  t=r/'staging/0001'
  subprocess.run(['02_Tools/tour-env/bin/python',str(d.A/'support_check.py'),str(t/'Reg/OT128.pcap')],check=True)
  shutil.copy(t/'Reg/QA/stages.jpg',r/'stages.jpg')
  for name in ('rgb.mp4','lidar.mp4'):shutil.copy(t/'Cal'/name,r/name)
  put.preview=subprocess.Popen(['bash',str(d.A/'preview.sh')])
  put.checked=True
 return orig(R,p,src,h,s)
d.put_file=put
d.receive('0001')
assert put.preview.wait()==0
