"""Send pending videos in release order from the durable MQ copy."""

from publish import entries, deliver, selected
from notify import receipts, send
import traceback
import time

while True:
    pending = [
        r
        for r in entries()
        if selected(r["ordinal"])
        and not (receipts / ("video-%d.json" % r["ordinal"])).exists()
    ]
    if not pending:
        break
    row = pending[0]
    k = row["ordinal"]
    try:
        print("sending", k, flush=True)
        deliver(row)
        if (receipts / f"upload-fail-{k}.json").exists():
            send(f"upload-ok-{k}", f"第 {k} 条视频补发成功，已核对飞书回执。")
    except Exception:
        traceback.print_exc()
        send(
            f"upload-fail-{k}",
            f"第 {k} 条视频飞书上传失败，原版已保存在 MQ，正在单独重试，后续识别和出片继续。",
        )
        time.sleep(90)
