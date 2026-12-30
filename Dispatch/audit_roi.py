"""Independent readback of the complete 94-case camera-crop review."""

import json
import subprocess
from collections import Counter
from pathlib import Path

from publish import Share, atomic, closing, digest, dump, io, run

root = Path("logs/roi/bilateral")
ids = json.loads(Path("logs/roi_ids.json").read_text())
before = json.loads(Path("cases.json").read_text())
policy = digest((root / "policy.json").read_bytes())
remote = subprocess.check_output(
    [
        "wellocean",
        "cd /dev/shm/vdgs-e2e && for n in "
        + " ".join(f"{n:04d}" for n in ids)
        + ';do if [ -f "$n/calibration.json" ];then sha256sum "$n/calibration.json";fi;done',
    ],
    text=True,
)
verified = {int(r.split()[1].split("/")[0]): r.split()[0] for r in remote.splitlines()}
rows = []
for n in ids:
    raw = (root / f"{n:04d}.json").read_bytes()
    r = json.loads(raw)
    assert (
        r["case"] == before[n - 1]
        and r["policy_sha256"] == policy
        and r["approved"] is False
    )
    assert (
        r["review_adapter_sha256"]
        == "0105cbc30ebf5864a774ab0fe84b94c430ebe358ff7cbd4e3689eebf55dedc7f"
    )
    assert r["status"] in ("recovered", "rejected")
    if r["status"] == "recovered":
        assert verified[n] == r["calibration_sha256"]
        assert [g["offset"] for g in r["groups"]] == [18, 37, 56]
        assert all(g["pass"] and g["detected_count"] == 6 for g in r["groups"])
        assert len(set(f for g in r["groups"] for f in g["frames"])) == 21
        assert len(r["pairs"]) == 3
        for pair in r["pairs"]:
            assert pair["pass"]
            for k, v in pair["errors"].items():
                assert 0 <= v <= r["config"]["max_pairwise_" + k]
    else:
        assert n not in verified
    rows.append(
        dict(
            n=n,
            stand=r["case"]["stand"],
            status=r["status"],
            calibration=verified.get(n),
            report=digest(raw),
        )
    )
print(len(rows), len(verified), Counter((r["stand"], r["status"]) for r in rows))
audit = dict(total=len(ids), recovered=len(verified), reviewed=rows)
atomic(Path("logs/roi/audit.json"), audit)
data = dump(audit)
with closing(Share()) as conn:
    conn.put(
        Path("ZBAA") / "Reg" / run / "review" / "roi-audit.json",
        io.BytesIO(data),
        digest(data),
        replace=True,
    )
