import re, subprocess as sp, json, sys, fcntl, time
from pathlib import Path

base = Path(__file__).resolve().parent
target = __import__('os').environ['VDGS_FEISHU_USER_ID']
chat = json.loads((base.parent / "Dispatch/receipts/kickoff.json").read_text())[
    "chat_id"
]
n = int(sys.argv[1])
assert n in range(10, 101, 10)
msg = f"VDGS 十例联调 · {n}%\n" + sys.argv[2]
with (base / "receipts/lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    path = base / f"receipts/{n:03}.json"
    if path.exists():
        print("sent", n)
        sys.exit()
    if n > 10:
        assert (base / f"receipts/{n - 10:03}.json").exists()
    for i in range(4):
        try:
            p = sp.run(
                [
                    "lark-cli",
                    "im",
                    "+messages-send",
                    "--as",
                    "bot",
                    "--user-id",
                    target,
                    "--text",
                    msg,
                    "--idempotency-key",
                    f"vdgs-261229-e2e-{n}",
                ],
                capture_output=True,
                timeout=50,
            )
            j = json.loads(p.stdout)
            assert j["ok"] and j["data"]["chat_id"] == chat and j["data"]["message_id"]
            path.write_text(
                json.dumps(dict(pct=n, msg=msg, receipt=j["data"]), ensure_ascii=False)
            )
            print("verified", n, j["data"]["message_id"][-6:])
            break
        except Exception:
            if i == 3:
                raise
            time.sleep(2)
