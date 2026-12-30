"""Prepare future stand geometry in tmpfs, keeping headroom for both renderers."""
import batch as b
import time
plan=b.read(b.Q/'locked.json')
assert len(plan)==200
for i in list(plan)[50:]:
 if i=='161':continue
 while True:
  last=int(b.read(b.Q/'progress.json')['verified'])+100
  if int(i)<=last+2:break
  if int(i)>last+42:
   time.sleep(90);continue
  cmd=f'cd ~/mingqi_workspace/VDGS && bash 06_Scripts/fleet200/preflight.sh {i} && test -f {b.RAM}/{i}/ready'
  r=b.sp.run(b.SSH+[cmd],capture_output=True,text=True,timeout=280)
  print(b.stamp(),i,r.returncode,(r.stdout+r.stderr)[-600:],flush=True)
  if not r.returncode:break
  if 'Reserved memory' in r.stdout:time.sleep(80);continue
  if 'requires clearance review' in r.stdout:break
  time.sleep(90)
