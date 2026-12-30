"""Run exactly one confirmed stage in the batch pipeline."""

import json
import sys
from pathlib import Path

from audit import audit as verify_projection
from data import Data
from estimate import estimate
from render import render
from send import BATCH, CHAT, HERE, send

from field.lidar import require
from runtime import calibrate


def process(reg, phase):
    if (HERE / "update.pause").exists():
        return 75
    out = reg / "Alignment"
    out.mkdir(exist_ok=True)
    remote = int(reg.name) > 50
    if remote:
        from network import REG, publish

        require(reg.parent == REG, "Unexpected working copy")
    if (out / "receipt.json").exists():
        receipt = json.loads((out / "receipt.json").read_text())
        require(
            receipt.get("ok")
            and receipt["data"]["chat_id"] == CHAT
            and receipt["data"].get("message_id"),
            "Verify existing receipt",
        )
        if remote:
            publish(reg.name, "deliver")
        return 0
    ready = json.loads((reg / "READY.json").read_text())
    require(
        ready["approved"]
        and ready["id"] == reg.name
        and ready["batch"] == reg.parent.name == BATCH
        and ready["airport"] == "ZHEC"
        and str(ready["stand"]) == "346"
        and ready["fps"] == 10
        and ready["frames"] == 900,
        "Wrong batch marker",
    )
    if phase == "render" and not remote and not (out / "verified.json").is_file():
        from local_copy import buffered

        buffered(reg, json.loads((out / "extrinsics.json").read_text()))
        return 75
    d = Data(reg)
    if not (out / "extrinsics.json").is_file():
        try:
            pose = estimate(d, out)
        except Exception as e:
            calibrate.write_json(
                out / "error.json",
                {"error": str(e), "diagnostics": getattr(e, "diagnostics", None)},
            )
            raise
    else:
        pose = json.loads((out / "extrinsics.json").read_text())
    if phase == "estimate":
        if (out / "error.json").exists():
            (out / "error.json").replace(out / "initial_error.json")
        if remote:
            publish(reg.name, "estimate")
            (out / "estimate.ok").touch()
        return 75
    render(d, pose, out)
    if not (out / "projection_check.json").exists():
        verify_projection(reg)
    if phase == "render":
        return 75
    if phase == "export":
        require(remote, "Cannot export the SSD segment to MQ")
        publish(reg.name, "render")
        (out / "export.ok").touch()
        return 75
    require(
        phase == "deliver"
        and (HERE / "release").is_file()
        and (not remote or (out / "export.ok").is_file()),
        "Unapproved delivery",
    )
    send(d, out)
    if remote:
        publish(reg.name, "deliver")
    return 0


if __name__ == "__main__":
    sys.exit(process(Path(sys.argv[1]), sys.argv[2]))
