"""Keep independent verification material on MQ before releasing RAM."""
import io
import subprocess as sp
from pathlib import Path
from contextlib import closing
from publish import digest,run
from inputs import Share

def store(n, folders):
    out=Path('ZHEC')/'Reg'/run/'review'/f'{n:04d}.tar'
    data=sp.check_output(['wellocean',f'cd /dev/shm/vdgs-e2e/{n:04d} && tar -cf - case.json inputs.sha256 calibration_run '+folders])
    with closing(Share()) as c:c.put(out,io.BytesIO(data),digest(data))
    print(out,len(data),digest(data))
if __name__=='__main__':store(603,'manual_recovery')
