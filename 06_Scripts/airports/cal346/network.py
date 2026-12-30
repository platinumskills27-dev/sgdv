"""Bounded tmpfs working set for the NFS3 segment, with checked MQ publication."""

import contextlib
import hashlib
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

from send import BATCH, CHAT, HERE

from field.lidar import digest, require
from runtime.calibrate import write_json

# Only the stand-independent libnfs helper is imported from the transfer tools.
spec = importlib.util.spec_from_file_location(
    "nfs_share", HERE.parent / "ZHEC346/share.py"
)
share = importlib.util.module_from_spec(spec)
spec.loader.exec_module(share)
STAGE = Path("/tmp") / f"vdgs-{BATCH}-{os.getuid()}"
ROOT = STAGE / "VDGS/ZHEC"
REG = ROOT / "Reg" / BATCH
CAL = ROOT / "Cal" / BATCH
LOG = HERE / "logs"
INPUTS = ("camera.json", "angles.csv", "fire.csv", "OT128.pcap")
OUTPUTS = (
    "extrinsics.json",
    "ground.json",
    "000.png",
    "450.png",
    "899.png",
    "frames.csv",
    "mapping.u32",
    "projection_check.json",
    "verified.json",
)


@contextlib.contextmanager
def connection():
    client = share.Share()
    try:
        yield client
    finally:
        client.close()


def prepare():
    STAGE.mkdir(mode=0o700, exist_ok=True)
    require(
        not STAGE.is_symlink()
        and STAGE.stat().st_uid == os.getuid()
        and STAGE.stat().st_mode & 0o077 == 0,
        "Unsafe temporary directory",
    )
    for d in (REG, CAL):
        d.mkdir(parents=True, exist_ok=True)


def check_key(key):
    require(
        len(key) == 3 and key.isdigit() and 51 <= int(key) <= 250,
        "Outside network segment",
    )


def fetch(client, local):
    rel = local.relative_to(ROOT)
    target = local.with_suffix(".partial")
    h = hashlib.sha256()
    with target.open("wb") as f:
        for block in client.read(rel):
            f.write(block)
            h.update(block)
    require(
        digest(target) == h.hexdigest() and target.stat().st_size > 0, "Bad download"
    )
    target.replace(local)
    return h.hexdigest()


def stage(key):
    check_key(key)
    prepare()
    reg = REG / key
    cal = CAL / key
    if (reg / "READY.json").exists():
        return True
    with connection() as c:
        ready = (reg / "READY.json").relative_to(ROOT)
        if c.stat(ready) is None:
            return False
        source = b"".join(c.read(ready))
        marker = json.loads(source)
        require(
            marker["approved"]
            and marker["id"] == key
            and marker["batch"] == BATCH
            and marker["airport"] == "ZHEC"
            and str(marker["stand"]) == "346"
            and marker["fps"] == 10
            and marker["frames"] == 900,
            "Unapproved input",
        )
        reg.mkdir(exist_ok=True)
        cal.mkdir(exist_ok=True)
        # On restart, reuse the exact verified outputs and never resend a received message.
        dest = reg / "Alignment"
        dest.mkdir(exist_ok=True)
        if c.stat((dest / "receipt.json").relative_to(ROOT)) is not None:
            for name in ["receipt.json", "verified.json"]:
                fetch(c, dest / name)
            receipt = json.loads((dest / "receipt.json").read_text())
            v = json.loads((dest / "verified.json").read_text())
            validate_receipt(receipt, v, key)
            write_json(LOG / f"{key}.sent.json", receipt)
            write_json(LOG / f"{key}.published.json", receipt)
            cleanup(key)
            return True
        require(
            shutil.disk_usage(STAGE).free > 1_800_000_000,
            "Insufficient tmpfs available",
        )
        cache = {
            p.name: fetch(c, p) for p in [*(reg / x for x in INPUTS), cal / "rgb.mp4"]
        }
        require((reg / "OT128.pcap").stat().st_size == 712800024, "Truncated PCAP")
        write_json(LOG / f"{key}.input.json", cache)
        if c.stat((dest / "verified.json").relative_to(ROOT)) is not None:
            for name in OUTPUTS:
                fetch(c, dest / name)
            fetch(c, cal / "alignment.mp4")
        for name in ("ground.json", "extrinsics.json"):
            if (
                not (dest / name).exists()
                and c.stat((dest / name).relative_to(ROOT)) is not None
            ):
                fetch(c, dest / name)
        temp = reg / "READY.tmp"
        temp.write_bytes(source)
        temp.replace(reg / "READY.json")
        return True


def validate_receipt(receipt, v, key):
    require(
        receipt["ok"]
        and receipt["identity"] == "bot"
        and receipt["batch"] == v["batch"] == BATCH
        and receipt["group"] == v["id"] == key
        and receipt["data"]["chat_id"] == CHAT
        and receipt["data"]["message_id"].startswith("om_")
        and receipt["alignment_sha256"] == v["alignment_sha256"],
        "Mismatched alignment receipt",
    )


def publish_one(client, local, replace=False):
    rel = local.relative_to(ROOT)
    want = digest(local)
    if client.stat(rel) is not None:
        if client.sha(rel) == want:
            return
        require(replace, f"Conflict {rel}")
    with local.open("rb") as f:
        client.put(rel, f, want, replace=replace)


def publish(key, phase):
    check_key(key)
    out = REG / key / "Alignment"
    with connection() as c:
        if phase == "estimate":
            for name in ("ground.json", "extrinsics.json"):
                publish_one(c, out / name)
        elif phase == "render":
            # verified.json is the completion marker, published after every other file.
            for name in OUTPUTS[:-1]:
                publish_one(c, out / name)
            publish_one(c, CAL / key / "alignment.mp4")
            publish_one(c, out / "verified.json")
            write_json(
                LOG / f"{key}.export.json",
                json.loads((out / "verified.json").read_text()),
            )
        elif phase == "deliver":
            receipt = json.loads((out / "receipt.json").read_text())
            v = json.loads((out / "verified.json").read_text())
            validate_receipt(receipt, v, key)
            publish_one(c, out / "receipt.json")
            write_json(LOG / f"{key}.published.json", receipt)
        else:
            raise ValueError(phase)


def cleanup(key):
    check_key(key)
    require((LOG / f"{key}.published.json").is_file(), "Unpublished sequence")
    for path in [REG / key, CAL / key]:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)


if __name__ == "__main__":
    command, key = sys.argv[1:]
    if command == "stage":
        sys.exit(0 if stage(key) else 75)
    publish(key, command)
