"""Recheck all groups through the mounted paths using per-PCAP full readback proofs."""
import batch as b,verify
from pathlib import Path
import contextlib,io
from nas import share,get,Q
proof={}
for l in Path('07_QA/store/stream.log').read_text().splitlines():
 if ' verified ' in l:
  _,_,k,h=l.split()
  proof[k]=h
assert len(proof)==51
with share() as s:
 for i in range(1,51):
  for k,h in b.json.loads(get(s,Q/f'case-{i:02}.json')).items():
   if k.endswith('.pcap'):proof[k]=h
assert len(proof)==101
verify.guard()
out=io.StringIO()
with contextlib.redirect_stdout(out):
 print('Every PCAP uses a full readback SHA-256 proof from its ingestion and a fresh size check on the mount.')
 total=0
 for batch in sorted((verify.BASE/'Reg').glob('*/cases.json')):
  total+=verify.review(batch.parent.name,proof)
 assert total==101
 print('verified cases',total,'links',verify.verify_index())
b.write(b.Q/'verify-mount-proof.log',out.getvalue())
print(out.getvalue())
