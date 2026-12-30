import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

vals = []
for _ in range(3):
    a = time.time()
    remote = float(subprocess.check_output(["wellocean", "date +%s.%N"]))
    b = time.time()
    vals.append(
        {
            "local_utc": datetime.fromtimestamp((a + b) / 2, UTC).isoformat(),
            "remote_utc": datetime.fromtimestamp(remote, UTC).isoformat(),
            "local_minus_remote_s": (a + b) / 2 - remote,
            "half_roundtrip_s": (b - a) / 2,
        }
    )
print([r["local_minus_remote_s"] for r in vals])
base = Path(__file__).resolve().parent / "comparison"
(base / ("clock_" + sys.argv[1] + ".json")).write_text(json.dumps(vals, indent=2))
