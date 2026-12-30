import fcntl
import json
import re
import subprocess as sp
import sys
import time

from inputs import base

receipts = base / "receipts"
receipts.mkdir(mode=0o700, exist_ok=True)
target = __import__('os').environ['VDGS_FEISHU_USER_ID']
chat = json.loads(
    (base.parent / "Calibration/src/output/legacy/receipts/initial.json").read_text()
)["data"]["chat_id"]


def send(key, text=None, video=None):
    assert re.fullmatch("[a-z0-9-]{1,30}", key)
    path = receipts / (key + ".json")
    with (receipts / ("send.lock" if video else "notice.lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            return json.loads(path.read_text())
        cmd = [
            "lark-cli",
            "im",
            "+messages-send",
            "--as",
            "bot",
            "--user-id",
            target,
            "--idempotency-key",
            "vdgs-e2e-261225-" + key,
        ]
        if video:
            assert video.is_file() and video.name.endswith(".mp4")
            cmd += ["--video", video.name, "--video-cover", "cover.jpg"]
        else:
            cmd += ["--text", "VDGS 联调 · " + text]
        for i in range(3):
            try:
                r = sp.run(
                    cmd,
                    cwd=video.parent if video else base,
                    timeout=480 if video else 45,
                    capture_output=True,
                )
                if r.returncode:
                    raise RuntimeError(
                        (r.stdout + r.stderr).decode(errors="replace")[-600:]
                    )
                j = json.loads(r.stdout)
                if not j.get("ok"):
                    raise RuntimeError(str(j.get("error"))[:400])
                break
            except Exception:
                if i == 2:
                    raise
                time.sleep(4)
        d = j["data"]
        if d["chat_id"] != chat or not d["message_id"]:
            raise RuntimeError("receipt mismatch")
        d.update(text=text, video=str(video) if video else None)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False))
        tmp.replace(path)
        print("verified", key, d["message_id"][-6:], flush=True)
        return d


if __name__ == "__main__":
    send(*sys.argv[1:])
