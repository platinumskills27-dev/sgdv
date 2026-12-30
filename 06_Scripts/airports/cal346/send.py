"""Send checked alignment videos to the approved original chat only."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from field.lidar import digest, require
from runtime.calibrate import write_json

TARGET = __import__('os').environ['VDGS_FEISHU_USER_ID']
CHAT = __import__('os').environ['VDGS_FEISHU_CHAT_ID']
BATCH = "ZHEC346_20261224"
HERE = Path(__file__).resolve().parent


def send(d, out):
    require(
        d.reg.parent.name == BATCH
        and d.reg.name.isdigit()
        and len(d.reg.name) == 3
        and 1 <= int(d.reg.name) <= 250,
        "Wrong recipient scope",
    )
    cal = d.video.parent
    key = "ZHEC346-20261224-align-" + d.reg.name
    meta = json.loads((out / "verified.json").read_text())
    require(
        meta["id"] == d.reg.name
        and meta["batch"] == BATCH
        and meta["frames"] == 900
        and meta["duration_s"] == 90
        and meta["alignment_sha256"] == digest(cal / "alignment.mp4"),
        "Invalid movie",
    )
    prior = HERE / "logs" / (d.reg.name + ".sent.json")
    if not prior.is_file() and not (out / "receipt.json").exists():
        # lark-cli requires paths relative to its working directory.
        staging = Path("/tmp")
        temp = tempfile.TemporaryDirectory(
            prefix=".align-" + d.reg.name + "-", dir=staging
        )
        upload = Path(temp.name)
        movie = upload / (BATCH + "_" + d.reg.name + "_alignment.mp4")
        shutil.copyfile(cal / "alignment.mp4", movie)
        require(digest(movie) == meta["alignment_sha256"], "Staging checksum failed")
        cover = upload / "cover.png"
        cover.write_bytes((out / "450.png").read_bytes())
        command = [
            "lark-cli",
            "im",
            "+messages-send",
            "--as",
            "bot",
            "--user-id",
            TARGET,
            "--video",
            movie.name,
            "--video-cover",
            cover.name,
            "--idempotency-key",
            key,
        ]
        try:
            result = subprocess.run(
                command, cwd=upload, capture_output=True, timeout=160, check=False
            )
            try:
                response = json.loads(result.stdout)
            except ValueError as exc:
                raise RuntimeError(
                    f"Unexpected lark-cli response {result.returncode} {result.stderr[:240]!r}"
                ) from exc
            require(
                result.returncode == 0
                and response.get("ok")
                and response.get("data", {}).get("message_id"),
                f"Upload failed {response.get('error')}",
            )
            response.update(
                batch=BATCH,
                group=d.reg.name,
                idempotency_key=key,
                alignment_sha256=meta["alignment_sha256"],
            )
            write_json(prior, response)
        finally:
            temp.cleanup()
    response = json.loads(
        (prior if prior.is_file() else out / "receipt.json").read_text()
    )
    require(
        response["ok"]
        and response["identity"] == "bot"
        and response["data"]["chat_id"] == CHAT
        and response["data"]["message_id"].startswith("om_")
        and response["idempotency_key"] == key
        and response["alignment_sha256"] == meta["alignment_sha256"],
        "Receipt mismatch. Do not resend",
    )
    write_json(out / "receipt.json", response)
    print("delivered", response["data"]["message_id"], flush=True)
