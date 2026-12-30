"""Wait for a contiguous delivered prefix or alert on queue failure or stale state."""

import json
import sys
import time
from pathlib import Path

log = Path(__file__).resolve().parent / "logs"
target = int(sys.argv[1])
while True:
    state = log / "status.json"
    s = json.loads(state.read_text())
    done = set(s["done"])
    retry = s["retry"]
    if (
        retry
        or time.time() - state.stat().st_mtime > 90
        or all(f"{i:03d}" in done for i in range(1, target + 1))
    ):
        print(
            s["time"],
            len(done),
            s["active"],
            s["retry"],
            time.time() - state.stat().st_mtime,
            flush=True,
        )
        break
    newest = max(p.stat().st_mtime for p in log.glob("*.sent.json"))
    if time.time() - newest > 480:
        print("No new receipts for 8 minutes", s["active"], flush=True)
        break
    time.sleep(15)
