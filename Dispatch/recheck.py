"""Recheck hard failures using preregistered disjoint medians, once each."""

import fcntl
import hashlib
import io
import json
import subprocess as sp
import time
from pathlib import Path

from dispatch import cases, cwd, issues, logs, run, ssh
from inputs import Share, base, binding, closing, files, remote
from notify import send
from publish import digest


def evaluate(n):
    c = cases[n - 1]
    d = remote(n)
    record = logs / f"{n:04d}.recheck.json"
    if record.exists():
        return
    if not ssh(f"test ! -f {d}/recovery/recovery.json || echo ok"):
        if json.loads(ssh(f"cat {d}/case.json")) != binding(c):
            raise ValueError("case mismatch")
        with closing(Share()) as conn:
            p, sha = files(c, conn)[0]
            data = b"".join(conn.read(p))
            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError("input digest")
        sp.run(
            [
                "wellocean",
                f"cd {d} && test ! -e calibration.json && cat > rgb.mp4 && sha256sum -c rgb.sha256",
            ],
            input=data,
            check=True,
        )
        cmd = cwd + f"nice -n 13 ./recover.sh {d}"
        job = sp.run(["wellocean", cmd], capture_output=True, timeout=180)
        if job.returncode not in (0, 3):
            raise RuntimeError(job.stderr[-400:])
    report = ssh(f"cat {d}/recovery/recovery.json").encode()
    obj = json.loads(report)
    if obj["status"] not in ("recovered", "rejected") or obj.get("case") != binding(c):
        raise ValueError(str(obj)[:600])
    with closing(Share()) as conn:
        conn.put(
            Path("ZBAA/Reg") / run / "review" / record.name,
            io.BytesIO(report),
            digest(report),
        )
    record.write_bytes(report)
    ssh(f"cd {d}; if test ! -f input.ready; then rm -f rgb.mp4; fi")
    print(n, obj["status"], flush=True)


if __name__ == "__main__":
    lock = (base / "recheck.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    for n in range(3, 402):
        log = logs / f"pre-{n}.log"
        while (
            not log.exists()
            and not (base / "pause").exists()
            and sp.run(
                ["systemctl", "--user", "is-active", "--quiet", "vdgs-precal-261225"]
            ).returncode
            == 0
        ):
            time.sleep(4)
        if (base / "pause").exists():
            break
        if not log.exists() or (issues / f"{n:04d}.json").exists():
            continue
        if "match_failed" in log.read_text():
            evaluate(n)
    else:
        results = [json.loads(p.read_text()) for p in logs.glob("*.recheck.json")]
        total = len(list(logs.glob("pre-*.log"))) - 3 + 1
        recovered = sum(r["status"] == "recovered" for r in results)
        if total == 401:
            send(
                "beijing-review",
                f"北京标定复核结束\n401 组中首次通过 {total - len(results)} 组。对 {len(results)} 组拒识样本采用三组固定错帧独立复核，新增通过 {recovered} 组，仍未通过 {len(results) - recovered} 组。未使用真值，也没有调整识别阈值。其余步骤继续运行。",
            )
