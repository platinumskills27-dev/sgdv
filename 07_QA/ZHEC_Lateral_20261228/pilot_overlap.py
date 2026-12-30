"""During pilot ingestion, compute only the following pilot with the existing locked worker."""
from batch import *
for j,i in enumerate(pilos[1:],1):
 prev=pilos[j-1]
 deadline=time.monotonic()+360
 while True:
  guard(M)
  assert time.monotonic()<deadline
  if (QA/f'ingest-{i}.json').exists():break
  if j==1 or (QA/f'ingest-{pilos[j-2]}.json').exists():
   if (QA/f'ingest-{prev}.json').exists():break
   rc=sp.run(['wellocean',f'test -s {ram}/work/{prev}/verified.json'],timeout=15).returncode
   if rc==0:
    if not (QA/f'ingest-{prev}.json').exists():
     render(i)
    break
  time.sleep(3)
