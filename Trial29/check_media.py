"""Verify every frame and stored clip in delivered chapters by re-reading MQ."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sys, json, hashlib, base64
from pathlib import Path
from publish import Share, site


def verify(k):
    with closing(Share()) as c:
        a = json.loads(Path("logs/" + k + ".json").read_bytes())
        src = site / "data" / k
        group = a["group"]
        manifest = json.loads(Path("manifest.json").read_bytes())[k]
        assert group["stand"] == manifest["case"]["stand"]
        assert group["id"] == k
        num = 0
        total = 0
        for filename, (digest, size) in a["files"].items():
            raw = b"".join(c.read(src / filename))
            assert len(raw) == size and hashlib.sha256(raw).hexdigest() == digest
            total += size
            if not filename.endswith(".js"):
                continue
            pref = f'ipsPut("{k}/{num // group["step"]}",'.encode()
            assert raw.startswith(pref) and raw.endswith(b");")
            for f in json.loads(raw[len(pref) : -2]):
                num += 1
                assert num == f["scan"] == f["guide"]["lidar_scan_id"]
                assert f["guide"]["source_seq"] == f["meta"]["seq"] == 2 * num - 1
                assert f["meta"]["decision_entry_id"] and f["meta"]["result_entry_id"]
                assert f["meta"]["approved"] is False and not f["meta"]["usable"]
                assert f["ms"] == num * 100
                assert f["video"] == (num + 1 if num < 900 else None)
                assert f["guide"]["video_frame_id"] == f["video"]
                assert bool(f["jpg"]) == bool(f["video"]) and bool(f["patch"]) == bool(
                    f["gear"]
                )
                for name in ["jpg", "patch"]:
                    if f[name]:
                        blob = base64.b64decode(f[name], validate=True)
                        assert blob[:2] == b"\xff\xd8" and blob[-2:] == b"\xff\xd9"
                points = base64.b64decode(f["q"], validate=True)
                assert points and len(points) % 8 == 0
        assert num == 900
        print(k, "OK", num, total, flush=True)


with ThreadPoolExecutor(max_workers=3) as pool:
    list(
        pool.map(
            verify,
            [x.zfill(4) for x in sys.argv[1:]] or ["%04d" % i for i in range(1, 11)],
        )
    )
