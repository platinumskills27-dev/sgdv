import io
import json
import subprocess as sp
import sys
import tarfile
import tempfile
from contextlib import closing
from pathlib import Path

from share import Share

H = Path.home()
MQ = H / "MQ/VDGS"
base = Path(__file__).resolve().parent
plan = base / "cases.json"


def build():
    cases = []
    for a in ["ZBAA", "ZHEC"]:
        for f in sorted(
            (MQ / a / "Reg").glob("*/cases.json"),
            key=lambda x: (x.parent.name != "Fleet30", x.parent.name),
        ):
            for r in json.loads(f.read_text()):
                cases.append(
                    dict(
                        airport=a,
                        batch=f.parent.name,
                        id=str(r["id"]),
                        stand=str(r["stand"]),
                    )
                )
    assert (
        len(cases) == 603
        and len({(x["airport"], x["batch"], x["id"]) for x in cases}) == 603
    )
    plan.write_text(json.dumps(cases, indent=2))


def files(c, conn):
    root = Path(c["airport"])
    sub = Path(c["batch"]) / c["id"]
    reg = root / "Reg" / sub
    paths = [root / "Cal" / sub / "rgb.mp4"] + [
        reg / x for x in ("angles.csv", "fire.csv", "OT128.pcap")
    ]
    if conn.stat(reg / "camera.json"):
        paths.append(reg / "camera.json")
    sums = {
        b: a
        for a, b in (
            line.split(None, 1)
            for line in b"".join(conn.read(reg / "SHA256SUMS")).decode().splitlines()
            if line
        )
    }
    return [
        (p, sums[str(p.relative_to(root))] if p.name != "camera.json" else conn.sha(p))
        for p in paths
    ]


def remote(n):
    return "/dev/shm/vdgs-e2e/%04d" % n


def put(n, c):
    with closing(Share()) as conn, tempfile.TemporaryDirectory(dir="/dev/shm") as local:
        paths = files(c, conn)
        for p, h in paths:
            with (Path(local) / p.name).open("wb") as f:
                for block in conn.read(p):
                    f.write(block)
        transfer(n, c, paths, local)


def binding(c):
    return c if c["id"] else dict(c, batch="Pilot_G518", id="01")


def transfer(n, c, paths, local):
    c = binding(c)
    d = remote(n)
    shell = f'set -eu; umask 077; test "$(stat -f -c %T /dev/shm)" = tmpfs; mkdir -p {d}; cd {d}; tar -mxf -; sha256sum -c inputs.sha256; touch input.ready'
    with sp.Popen(["wellocean", shell], stdin=sp.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdin, mode="w|", bufsize=1024 * 1024) as t:
            for p, h in paths:
                t.add(Path(local) / p.name, arcname=p.name)
            for name, data in [
                ("inputs.sha256", "".join(f"{h}  {p.name}\n" for p, h in paths)),
                ("case.json", json.dumps(c)),
            ]:
                item = tarfile.TarInfo(name)
                item.size = len(data.encode())
                t.addfile(item, io.BytesIO(data.encode()))
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("input transport or checksum failed")


if __name__ == "__main__":
    if not plan.exists():
        build()
    cases = json.loads(plan.read_text())
    if sys.argv[1] == "check":
        conn = Share()
        for i, c in enumerate(cases, 1):
            try:
                assert all(conn.stat(p)[7] > 0 for p, h in files(c, conn))
            except Exception as e:
                print(i, c, e)
        print("checked", len(cases))
    else:
        i = int(sys.argv[1])
        print(cases[i - 1])
        put(i, cases[i - 1])
