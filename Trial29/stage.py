from pathlib import Path
import json, hashlib, io, tarfile, subprocess as sp, sys, time
from contextlib import closing

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Dispatch"))
from share import Share

b = "ZHEC_TEST10_20261228"
root = Path("ZHEC")
reg = Path("Reg") / b


def read(p):
    buf = b"".join(s.read(root / p))
    assert hashlib.sha256(buf).hexdigest() == sums[str(p)]
    return buf


with closing(Share()) as s:
    sums = {
        t: h
        for h, t in (
            a.split(None, 1)
            for a in b"".join(s.read(root / reg / "files.sha256")).decode().splitlines()
        )
    }
    stands = json.loads(read(reg / "stands.json"))
    cases = json.loads(read(reg / "cases.json"))
    manifest = {}
    for k, stand in stands.items():
        case = dict(
            airport="ZHEC", batch=b, id=k, stand=str(stand), replay_id="t29-" + k
        )
        cfg = json.loads(read(Path("CONFIG") / b / k / "config.json"))
        (target,) = [v["id"] for v in cfg["stop_lines"] if v["target"]]
        assert (
            cases[k]["stand"] == str(stand) == str(cfg["stand"])
            and cases[k]["bar"] == target
        )
        plan = dict(planned_type=cases[k]["model"], target_stop_id=target)
        paths = [Path("Cal") / b / k / "rgb.mp4"] + [
            reg / k / f for f in ("camera.json", "angles.csv", "fire.csv", "OT128.pcap")
        ]
        hashes = {str(p): sums[str(p)] for p in paths}
        assert all(s.stat(root / p)[7] > 0 for p in paths)
        manifest[k] = dict(case=case, plan=plan, hashes=hashes)
    assert len(manifest) == 10
    Path("manifest.json").write_text(json.dumps(manifest, indent=2))
    for x in sys.argv[1:]:
        k = x.zfill(4)
        r = manifest[k]
        d = "/dev/shm/trial29/" + k
        cmd = f"set -eu; umask 077; mkdir -p {d}; cd {d}; test ! -e input.ready; test $(stat -f -c %T .) = tmpfs; tar -mxf -; sha256sum -c inputs.sha256; touch input.ready"
        print("start", k, time.ctime(), flush=True)
        with sp.Popen(["wellocean", cmd], stdin=sp.PIPE) as pr:
            with tarfile.open(fileobj=pr.stdin, mode="w|", bufsize=1024 * 1024) as t:

                def put(name, buf):
                    e = tarfile.TarInfo(name)
                    e.size = len(buf)
                    t.addfile(e, io.BytesIO(buf))

                for name, h in r["hashes"].items():
                    put(Path(name).name, read(Path(name)))
                put(
                    "inputs.sha256",
                    "".join(
                        h + "  " + Path(y).name + "\n" for y, h in r["hashes"].items()
                    ).encode(),
                )
                for n in ["case", "plan"]:
                    put(n + ".json", json.dumps(r[n]).encode())
            pr.stdin.close()
            assert pr.wait() == 0
        print("ready", k, time.ctime(), flush=True)
