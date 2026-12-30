"""Read-only fallback over the same MQ export. Use tmpfs for transient decode."""
import sys,ctypes as c,os,tempfile,hashlib,json
from pathlib import Path
from contextlib import contextmanager
sys.path.insert(0,str(Path.home()/'mingqi_workspace/VDGS/06_Scripts/fleet200'))
from share import Share,path
from 测试验证.评估.pilot import CASES
catalog={r['key'][5:]:r for r in map(json.loads,(CASES/'ZBAA.jsonl').read_text().splitlines())}

@contextmanager
def temporary(key,video=False,scans=None):
    if key not in catalog or key.startswith('Blind'):raise ValueError(key)
    s=Share()
    try:
        with tempfile.TemporaryDirectory(dir='/dev/shm') as base:
            base=Path(base)
            if video:
                dest=base/'rgb.mp4'
                digest=hashlib.sha256()
                with dest.open('wb') as f:
                    for chunk in s.read('Cal/'+key+'/rgb.mp4'):
                        digest.update(chunk);f.write(chunk)
                if digest.hexdigest()!=catalog[key]['rgb']: raise ValueError('RGB hash mismatch')
                yield dest
            else:
                for name in ['angles.csv','fire.csv']:
                    (base/name).write_bytes(b''.join(s.read('Reg/'+key+'/'+name)))
                h=c.c_void_p()
                s.call('open',path('Reg/'+key+'/OT128.pcap'),os.O_RDONLY,c.byref(h))
                try:
                    with (base/'OT128.pcap').open('wb') as f:
                        f.truncate(712800024)
                        for offset,n in [(0,40)]+[(24+int(i)*792000,792000) for i in scans]:
                            buf=c.create_string_buffer(n)
                            ret=s.call('pread',h,c.c_uint64(offset),c.c_uint64(n),buf)
                            if ret!=n: raise IOError('short scan read')
                            f.seek(offset);f.write(buf.raw)
                finally:s.call('close',h)
                yield base
    finally:s.close()
