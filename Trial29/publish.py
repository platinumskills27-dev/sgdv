from pathlib import Path
import subprocess as sp, io, sys, tarfile, hashlib, json, os, re
from contextlib import closing

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Dispatch"))
from share import Share

site = Path("ZHEC/Site/vdgs/Trial29_20261229")


def dump(t):
    return json.dumps(t, separators=(",", ":"), ensure_ascii=False).encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def put(f, b):
    root = site / f
    if "/" not in f and c.stat(root) and c.sha(root) == sha(b):
        return
    c.put(root, io.BytesIO(b), sha(b), replace=True)


def case(k):
    assert k in json.loads(Path("manifest.json").read_text())
    p = "cd ~/mingqi_workspace/VDGS/Trial29; ./pack.sh /dev/shm/trial29/" + k
    files = {}
    with sp.Popen(["wellocean", p], stdout=sp.PIPE) as r:
        with tarfile.open(mode="r|", fileobj=r.stdout, bufsize=1024 * 1024) as tar:
            for h in tar:
                assert h.isfile() and re.fullmatch("[a-z0-9_.]+", h.name)
                b = tar.extractfile(h).read()
                if h.name == "audit.json":
                    a = json.loads(b)
                    assert a["files"] == files
                put("data/" + k + "/" + h.name, b)
                files[h.name] = [sha(b), len(b)]
        assert r.wait() == 0
    assert len(files) == 73 and a["group"]["id"] == k
    Path("logs/" + k + ".json").write_bytes(b)
    print(
        "verified",
        k,
        a["group"]["stats"],
        "MB",
        sum(x[1] for x in files.values()) / 1e6,
        flush=True,
    )


def ui():
    catalog = [
        json.loads(p.read_bytes())["group"]
        for p in sorted(Path("logs").glob("[0-9][0-9][0-9][0-9].json"))
    ]
    assert catalog
    for g in catalog:
        cache = Path("logs/" + g["id"] + ".bands.json")
        if not cache.exists():
            import gzip

            src = site / "data" / g["id"]
            frames = json.loads(b"".join(c.read(src / "frames.json")))
            cal = json.loads(
                gzip.decompress(b"".join(c.read(src / "calibration.json.gz")))
            )
            modes = "".join(r[3][0] for r in frames)
            assert len(modes) == g["count"]
            cache.write_bytes(dump(dict(modes=modes, method=cal["solver_method"])))
        g.update(json.loads(cache.read_text()))
    for f in ("ips.js", "ui.css"):
        put(f, (Path("viewer") / f).read_bytes())
    put("catalog.js", b"window.catalog=" + dump(catalog) + b";")
    put("index.html", Path("viewer/index.html").read_bytes())
    print("published", len(catalog))


if __name__ == "__main__":
    with closing(Share()) as c:
        for a in sys.argv[1:]:
            if a == "ui":
                ui()
            else:
                case(a.zfill(4))
