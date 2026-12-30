"""Run the image-only calibration stage ahead of GPU replay on Beijing inputs."""

import hashlib
import io
import tarfile

from dispatch import (
    Share,
    base,
    binding,
    cases,
    closing,
    dump,
    fcntl,
    logs,
    remote,
    sp,
    ssh,
)
from inputs import files


def cal(n, c):
    d = remote(n)
    if ssh(f"test ! -e {d} || echo occupied"):
        return
    with closing(Share()) as client:
        inputs = files(c, client)
        if len(inputs) != 4:
            raise ValueError("unexpected camera")
        p, sha = inputs[0]
        video = b"".join(client.read(p))
        if hashlib.sha256(video).hexdigest() != sha:
            raise ValueError("RGB digest mismatch")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in [
            ("case.json", dump(binding(c))),
            ("rgb.mp4", video),
            ("rgb.sha256", f"{sha}  rgb.mp4\n".encode()),
        ]:
            item = tarfile.TarInfo(name)
            item.size = len(data)
            tar.addfile(item, io.BytesIO(data))
    command = f'''set -eu; umask 077; mkdir {d}; cd {d}; tar -xf -; sha256sum -c rgb.sha256
cd ~/mingqi_workspace/VDGS/Dispatch
rc=0; nice -n 12 ./cal.sh {d} || rc=$?
cd {d}
if [ "$rc" = 0 ]; then rm -f rgb.mp4 calibration_run/frame.png calibration_run/review.png
elif [ "$rc" = 3 ]; then rm -f rgb.mp4; touch rejected
fi
exit "$rc"'''
    r = sp.run(
        ["wellocean", command], input=buf.getvalue(), capture_output=True, timeout=150
    )
    log = logs / f"pre-{n}.log"
    log.write_bytes(r.stdout + r.stderr)
    print(
        n,
        c["stand"],
        r.returncode,
        (r.stderr.decode()[-230:] if r.returncode else ""),
        flush=True,
    )
    if r.returncode not in (0, 3):
        raise RuntimeError(r.stderr[-350:])


if __name__ == "__main__":
    lock = (base / "precal.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    for n in range(3, 402):
        if (base / "published" / f"{n:04d}.json").exists() or (
            base / "issues" / f"{n:04d}.json"
        ).exists():
            continue
        if (base / "pause").exists():
            break
        cal(n, cases[n - 1])
