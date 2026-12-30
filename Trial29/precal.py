from algorithm.joint import solve_once
from algorithm.crossbars import recover
from pathlib import Path
import sys

d = Path("/dev/shm/trial29") / sys.argv[1]
c, r = solve_once(d)
print(d.name, r["reason"], r["exit_code"])
if r["exit_code"] == 3:
    r = recover(d, c, r)
    print(d.name, r["reason"], r["exit_code"])
assert (d / "calibration_run/attempt.json").exists() and not (
    d / "load.ready.json"
).exists()
if int(d.name) >= 5:
    (d / "input.ready").unlink()
    (d / "OT128.pcap").unlink()
