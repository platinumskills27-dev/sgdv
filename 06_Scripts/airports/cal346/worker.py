"""Review-ready, independently scheduled estimation, rendering, publication and send."""

import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
BATCH = "ZHEC346_20261224"
LOG = HERE / "logs"
LOG.mkdir(exist_ok=True)
LOCK = (HERE / "worker.lock").open("a+")
fcntl.flock(LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
os.environ.update(
    PYTHONPATH=str(Path.cwd()), OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1"
)
STAGE = Path("/tmp") / f"vdgs-{BATCH}-{os.getuid()}"
REMOTE = STAGE / "VDGS/ZHEC/Reg" / BATCH
done = set()
delay = {}
active = {}


def enqueue(phase, key, reg):
    if (
        phase in active
        or any(k == key for k, _ in active.values())
        or time.time() < delay.get(key, 0)
    ):
        return
    script = (
        [str(HERE / "network.py"), "stage", key]
        if phase == "stage"
        else [str(HERE / "run.py"), str(reg), phase]
    )
    with (LOG / (key + ".log")).open("a") as f:
        child = subprocess.Popen(
            [sys.executable, "-Bu", *script], stdout=f, stderr=subprocess.STDOUT
        )
        active[phase] = (key, child)
    if phase != "stage":
        print(time.ctime(), key, phase, flush=True)


def collect():
    for phase, (key, child) in list(active.items()):
        rc = child.poll()
        if rc is None:
            continue
        del active[phase]
        if rc == 0 and phase == "deliver":
            done.add(key)
        elif rc == 75 and phase == "stage":
            delay[key] = time.time() + 4
        elif rc not in (0, 75):
            delay[key] = time.time() + 60
        if phase != "stage" or rc != 75:
            print(time.ctime(), key, phase, "rc", rc, "done", len(done), flush=True)


def local(reg, key, remote):
    if not (reg / "READY.json").is_file():
        return
    out = reg / "Alignment"
    if (out / "receipt.json").is_file():
        if remote and not (LOG / f"{key}.published.json").exists():
            enqueue("deliver", key, reg)
            return
        r = json.loads((out / "receipt.json").read_text())
        if (
            r.get("ok")
            and r.get("group") == key
            and r.get("batch") == BATCH
            and r.get("data", {}).get("chat_id")
            == __import__('os').environ['VDGS_FEISHU_CHAT_ID']
            and r["data"].get("message_id")
        ):
            done.add(key)
            return
    if not (out / "extrinsics.json").is_file() or (
        remote and not (out / "estimate.ok").is_file()
    ):
        enqueue("estimate", key, reg)
    elif not (out / "verified.json").is_file():
        enqueue("render", key, reg)
    elif remote and not (out / "export.ok").is_file():
        enqueue("export", key, reg)
    elif (HERE / "release").is_file():
        enqueue("deliver", key, reg)


def queue():
    ssd = subprocess.run(
        ["findmnt", "-no", "TARGET", "-S", "/dev/sdb3"],
        text=True,
        capture_output=True,
        check=False,
    ).stdout.strip()
    if ssd and os.path.ismount(ssd):
        folder = Path(ssd) / "VDGS/ZHEC/Reg" / BATCH
        for j in range(1, 51):
            key = f"{j:03d}"
            if key not in done:
                local(folder / key, key, False)
    if not (
        "050" in done
        or (ssd and (Path(ssd) / "VDGS/ZHEC/Reg" / BATCH / "050/READY.json").is_file())
    ):
        return
    pending = []
    free = shutil.disk_usage("/tmp").free
    for j in range(51, 251):
        key = f"{j:03d}"
        if any(k == key for k, _ in active.values()):
            pending.append(key)
            continue
        if (LOG / f"{key}.published.json").is_file():
            done.add(key)
            for path in (REMOTE / key, STAGE / "VDGS/ZHEC/Cal" / BATCH / key):
                if path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path)
            continue
        if (REMOTE / key / "READY.json").is_file():
            pending.append(key)
            local(REMOTE / key, key, True)
            continue
        if len(pending) < 3 and free > 2_100_000_000:
            enqueue("stage", key, REMOTE / key)
        break


while len(done) < 250:
    try:
        collect()
        queue()
        tmp = LOG / "status.tmp"
        tmp.write_text(
            json.dumps(
                {
                    "time": time.ctime(),
                    "done": sorted(done),
                    "active": {k: v[0] for k, v in active.items()},
                    "retry": [
                        k
                        for k in delay
                        if k not in done
                        and delay[k] > time.time()
                        and not (
                            int(k) > 50 and not (REMOTE / k / "READY.json").exists()
                        )
                    ],
                },
                indent=2,
            )
        )
        tmp.replace(LOG / "status.json")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        traceback.print_exc()
    time.sleep(2)
