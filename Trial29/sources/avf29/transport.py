"""Trial29 TEST namespace only. No production connection or Redis configuration fallback."""

import hashlib
import json
import time

import redis

from .slots import check


def encode(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def lease_ok(lease, ctx):
    now = time.time_ns() // 1_000_000
    return (
        all(lease[k] == ctx[k] for k in ("instance_id", "run_id", "config_hash", "bundle_id"))
        and lease["heartbeat_at_ms"] <= now < lease["valid_until_ms"] <= lease["heartbeat_at_ms"] + 3000
    )


class Bus:
    def __init__(self, ready):
        self.ctx = ready
        self.db = redis.Redis(
            host="127.0.0.1", port=16379, db=0, socket_timeout=3, socket_connect_timeout=3
        )
        p = ready["namespace"]
        self.r = p + "recognize:test:" + ready["replay_id"] + ":"
        self.context, self.layout, self.lease, self.frame, self.ack = [
            p + k
            for k in (
                "trial:context",
                "runtime:shm_meta",
                "runtime:recognizer",
                "trial:frame",
                "trial:ack",
            )
        ]
        self.cursor, self.stream, self.latest, self.cap = [
            self.r + k for k in ("cursor", "results", "latest", "capabilities")
        ]
        self.meta = json.loads(self.db.get(self.layout))
        self.identity = {k: ready[k] for k in ("instance_id", "run_id")}
        self.last = self.cap_bytes = None
        self.validate(self.db, None)

    def validate(self, db, frame):
        ctx, meta, lease, current = db.mget(self.context, self.layout, self.lease, self.frame)
        check(json.loads(ctx) == self.ctx and json.loads(meta) == self.meta, "Load identity changed")
        check(lease and lease_ok(json.loads(lease), self.ctx), "lost recognizer lease")
        if frame:
            check(current == frame, "in-flight frame changed")

    def wait(self, i):
        until = time.monotonic() + 60
        while time.monotonic() < until:
            frame = self.db.get(self.frame)
            if frame:
                notice = json.loads(frame)
                if notice["seq"] == i:
                    check(
                        notice["writer_id"] == self.ctx["writer_id"]
                        and notice["scene_version"] == 1
                        and notice["last"] is (i == self.ctx["scan_count"]),
                        "unexpected notice",
                    )
                    self.validate(self.db, frame)
                    return frame, notice
                check(notice["seq"] == i - 1, "skipped frame")
            time.sleep(0.005)
        raise TimeoutError(f"Load stalled before scan {i}")

    def claim(self, engine, frame):
        lib = engine.contour.lib
        names = sorted(lib.records)
        visual = sorted(engine.classes)
        unsupported = {
            n: ["UNVALIDATED"]
            + ([] if n in visual else ["NO_VISUAL_CLASS"])
            + ([] if n in names else ["OUT_OF_LIBRARY"])
            for n in sorted(set(names + visual))
        }
        self.cap_bytes = encode(
            dict(
                self.identity,
                bundle_id=self.ctx["bundle_id"],
                config_hash=self.ctx["config_hash"],
                taxonomy=lib.version,
                models_version=self.ctx.get("models_version"),
                library_subtypes=names,
                visual_subtypes=visual,
                supported_subtypes=[],
                validation_ref=None,
                unsupported_reasons=unsupported,
                preview_only=True,
                approved=False,
            )
        )
        self.commit(frame, "start")

    def publish(self, frame, seq, data):
        cursor = encode(dict(self.identity, seq=seq, payload_digest=sha(data)))
        self.commit(frame, "row", seq, data, cursor)
        self.last = cursor

    def confirm(self, frame, i):
        self.commit(frame, "ack", i)

    def commit(self, frame, operation, seq=0, data=None, cursor=None):
        for attempt in range(8):
            try:
                with self.db.pipeline() as q:
                    q.watch(
                        self.context,
                        self.layout,
                        self.lease,
                        self.frame,
                        self.cursor,
                        self.cap,
                        self.ack,
                        self.stream,
                    )
                    self.validate(q, frame)
                    current, cap, ack = q.mget(self.cursor, self.cap, self.ack)
                    if operation == "start":
                        check(
                            not q.exists(self.cursor, self.cap, self.stream, self.latest, self.ack),
                            "domain already used",
                        )
                        q.multi()
                        q.set(self.cap, self.cap_bytes, nx=True)
                    else:
                        check(cap == self.cap_bytes, "capabilities changed")
                        if operation == "row" and current == cursor:
                            tail = q.xrevrange(self.stream, count=1)
                            check(
                                tail
                                and tail[0][1][b"payload"] == data
                                and q.get(self.latest) in (None, data)
                                and q.xlen(self.stream) == seq + 1,
                                "conflicting retry",
                            )
                            return
                        check(current == self.last, "cursor mismatch")
                        if operation == "ack":
                            check(
                                ack == (None if seq == 1 else str(seq - 1).encode())
                                and json.loads(current)["seq"] == seq * 2 - 1,
                                "wrong ACK order",
                            )
                            q.multi()
                            q.set(self.ack, str(seq))
                        else:
                            check(
                                seq == (0 if current is None else json.loads(current)["seq"] + 1)
                                and q.xlen(self.stream) == seq,
                                "result gap",
                            )
                            q.multi()
                            q.xadd(self.stream, {"payload": data}, maxlen=120000, approximate=True)
                            q.set(self.latest, data, px=200)
                            q.set(self.cursor, cursor)
                    replies = q.execute()
                    check(
                        len(replies) == (3 if operation == "row" else 1) and all(replies),
                        "Redis commit failed",
                    )
                    return
            except redis.WatchError:
                continue
            except (redis.ConnectionError, redis.TimeoutError):
                if operation == "ack" and self.db.get(self.ack) == str(seq).encode():
                    return
                if operation != "row":
                    raise
        raise RuntimeError("unresolved Redis transaction")

    def verify(self, path, count):
        check(
            self.db.xlen(self.stream) == count and self.db.get(self.cursor) == self.last,
            "stream length/cursor",
        )
        start = "-"
        n = 0
        digest = hashlib.sha256()
        with path.open("rb") as f:
            while n < count:
                rows = self.db.xrange(self.stream, min=start, count=100)
                check(rows, "stream gap")
                for entry, fields in rows:
                    data = fields[b"payload"]
                    line = f.readline()
                    check(line == data + b"\n" and json.loads(data)["seq"] == n, "archive mismatch")
                    digest.update(line)
                    n += 1
                start = b"(" + entry
            check(
                n == count and not f.read(1) and json.loads(self.last)["payload_digest"] == sha(data),
                "archive tail",
            )
        return digest.hexdigest()
