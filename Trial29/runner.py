"""Run one real case after Cal, using the isolated scene+AV handshake. On failure keep evidence."""

from pathlib import Path
import subprocess as sp, time, sys, json, signal, os

base = Path(__file__).resolve().parent
d = Path(sys.argv[1])
assert d.parent == Path("/dev/shm/trial29") and d.name in [
    "%04d" % i for i in range(2, 11)
]
assert (d / "input.ready").exists() and (d / "calibration.json").is_file()
assert not (d / "load.ready.json").exists()


def run(what, detach=False):
    print(d.name, what, time.strftime("%H:%M:%S"), flush=True)
    f = (d / (what + ".log")).open("ab")
    task = sp.Popen(
        [str(base / (what + ".sh")), str(d)], cwd=base, stdout=f, stderr=sp.STDOUT
    )
    if detach:
        return task
    rc = task.wait()
    if rc:
        raise RuntimeError(
            (d, what, rc, (d / (what + ".log")).read_text(errors="replace")[-800:])
        )


def handle(*a):
    raise InterruptedError()


signal.signal(signal.SIGTERM, handle)
p = run("load", True)
try:
    for i in range(1200):
        if p.poll() != None:
            raise RuntimeError((d / "load.log").read_text(errors="replace")[-800:])
        if (d / "load.ready.json").is_file():
            break
        time.sleep(0.1)
    else:
        raise TimeoutError("loader")
    run("infer")
    assert (d / "infer.done.json").is_file() and (d / "load.done.json").is_file()
    run("decide")
    print((d / "decision.done.json").read_text()[:640], flush=True)
finally:
    if p.poll() is None:
        p.terminate()
    p.wait(timeout=40)
