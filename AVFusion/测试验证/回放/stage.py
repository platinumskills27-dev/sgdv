"""Whitelist only sensor inputs and independent calibration, never GT."""
from pathlib import Path
import sys,hashlib,tarfile,json,io,os
root=Path.home()/'MQ/VDGS/ZHEC'
if not (Path.home()/'MQ').is_mount():raise RuntimeError('MQ unavailable')
batch='ZHEC346_20261224'
key=sys.argv[1]
if not key.isdigit() or not 51<=int(key)<=250 or len(key)!=3:raise ValueError(key)
r=root/'Reg'/batch/key
if json.loads((r.parent/'stands.json').read_text())[key]!='346':raise ValueError('stand')
expected={Path(x.split()[1]).name:x.split()[0] for x in (r/'SHA256SUMS').read_text().splitlines()}
inputs=[root/'Cal'/batch/key/'rgb.mp4',*(r/n for n in ('OT128.pcap','angles.csv','fire.csv','camera.json','Alignment/extrinsics.json','Alignment/frames.csv'))]
manifest={}
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as tar:
    for src in inputs:
        if not src.is_file() or src.is_symlink(): raise ValueError(src)
        with src.open('rb') as fp:
            digest=hashlib.file_digest(fp,'sha256').hexdigest()
            if src.name in expected and digest!=expected[src.name]:raise ValueError(src)
            manifest[src.name]=digest
            fp.seek(0)
            item=tarfile.TarInfo(src.name);item.size=src.stat().st_size
            tar.addfile(item,fp)
    b=json.dumps(manifest).encode()
    item=tarfile.TarInfo('input.json');item.size=len(b)
    tar.addfile(item,io.BytesIO(b))
