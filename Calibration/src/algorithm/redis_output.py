"""Publish one completed calibration as a persistent Redis hash field."""

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import cv2 as cv

from .common import require
from .contract import check_product
from .result import FRAMES, LINE_SCHEMA, UPGRADE_SCHEMA

FIELD = "calibration.json"
LINE_FIELD = "stand_line.json"
URL_ENV = "VDGS_REDIS_URL"


class Conflict(Exception):
    """The existing field or its lifetime cannot safely be changed."""


def add_options(parser):
    parser.add_argument(
        "--redis",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Publish a successful single run. Defaults on when VDGS_REDIS_URL is set.",
    )


def requested(args):
    return args.redis if args.redis is not None else bool(os.environ.get(URL_ENV))


def load_result(folder):
    """Read each file once and publish exactly the bytes bound by the run manifest."""
    run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    expected = {"auto": "vdgs.auto-run.v1", "manual": "vdgs.field-run.v1"}[run["mode"]]
    if run["schema"] == UPGRADE_SCHEMA:
        require(
            run["source_schema"] == expected
            and run["stand_line_schema"] == LINE_SCHEMA
            and all(
                re.fullmatch(r"[a-f0-9]{64}", run[name])
                for name in ("source_run_sha256", "source_calibration_sha256")
            ),
            "Missing upgrade provenance",
        )
    else:
        require(run["schema"] == expected, "Unknown run schema")
    require(
        run["exit_code"] == 0
        and run["approved"] is False
        and run["calibration"] == FIELD
        and run["match_status"] == "matched"
        and not (folder / "match_failed.json").exists(),
        "Expected a completed, matched, single run",
    )
    payload = (folder / FIELD).read_bytes()
    checksum = hashlib.sha256(payload).hexdigest()
    require(
        checksum == run["calibration_sha256"] == run["artifacts_sha256"][FIELD],
        "Calibration digest mismatch",
    )
    doc = json.loads(payload.decode("utf-8"))
    # Reject NaN/Infinity even in uninterpreted optional fields.
    json.dumps(doc, allow_nan=False)
    check_product(doc)
    require(
        run["schema_version"] == doc["schema"]
        and run.get("stand_line_schema") == doc["stand_line"].get("schema")
        and all(
            run[k] == doc[k]
            for k in (
                "airport",
                "stand",
                "mode",
                "layout_id",
                "status",
                "algorithm_sha256",
            )
        )
        and all(run[k] == doc["match"][k] for k in ("observed_count", "expected_count"))
        and run["match_scope"] == doc["match"]["scope"]
        and doc["coordinate_convention"] == FRAMES
        and doc["provenance"]["independent_ground_truth_verified"] is False
        and re.fullmatch(r"[a-f0-9]{64}", doc["algorithm_sha256"])
        and re.fullmatch(r"[A-Z]{4}", doc["airport"])
        and re.fullmatch(r"[A-Z0-9_-]{1,64}", doc["stand"]),
        "Calibration does not belong to this run",
    )
    key = f"vdgs:calibration:{doc['airport']}:{doc['stand']}"
    return key, payload, checksum


def line_payload(airport, stand, layout_id, rows, payload=None):
    """Serialize one S-frame catalog entry, with evidence only from its bound run."""
    from .result import build_stand_line

    status = "MISSING"
    observations = mode = checksum = None
    if payload is not None:
        doc = json.loads(payload)
        check_product(doc)
        line = doc["stand_line"]
        require(
            (airport, stand, layout_id)
            == (doc["airport"], doc["stand"], doc["layout_id"])
            and rows == line["template_stops"]
            and doc["coordinate_convention"] == FRAMES,
            "Calibration does not match this stand template",
        )
        observations = line["observed_x_m"]
        mode = doc["mode"]
        checksum = hashlib.sha256(payload).hexdigest()
        status = (
            "SIMULATION"
            if doc["camera"]["status"] == "simulation_nominal"
            else "UNVERIFIED"
        )
        if (
            mode == "manual"
            and doc["ground"]["source"] == "measured_ot128"
            and doc["camera"]["status"] == "field_estimate"
        ):
            status = "FIELD_UNVERIFIED"
    record = {
        "translation_unit": "m",
        "measurement_source": status,
        "missing_field_observation": status != "FIELD_UNVERIFIED",
        "calibration_sha256": checksum,
        **build_stand_line(airport, stand, layout_id, rows, observations, mode=mode),
    }
    return json.dumps(
        record, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def read_persistent(tx, key):
    """Read a watched pair, including field-level expiry checks on Redis 7.4+."""
    from redis import ResponseError

    if tx.pttl(key) >= 0:
        raise Conflict("key_has_ttl")
    fields = [FIELD, LINE_FIELD]
    values = tx.hmget(key, fields)
    present = [
        name for name, value in zip(fields, values, strict=True) if value is not None
    ]
    if present:
        try:
            ttl = tx.execute_command("HPTTL", key, "FIELDS", len(present), *present)
        except ResponseError as exc:
            if not str(exc).lower().startswith("unknown command"):
                raise
        else:
            if ttl != [-1] * len(present):
                raise Conflict("field_has_ttl")
    return values


def store(client, key, payload, replace_sha256=None):
    """Bind both fields under WATCH, preserving unrelated hash fields."""
    with client.pipeline() as tx:
        tx.watch(key)
        old, previous = read_persistent(tx, key)
        if old == payload:
            action = "unchanged"
        elif old is None:
            if replace_sha256 is not None:
                raise Conflict("missing_previous")
            action = "created"
        elif hashlib.sha256(old).hexdigest() == replace_sha256:
            action = "replaced"
        else:
            raise Conflict("version_conflict")
        doc = json.loads(payload)
        lines = line_payload(
            doc["airport"],
            doc["stand"],
            doc["layout_id"],
            doc["stand_line"]["template_stops"],
            payload,
        )
        if previous is not None:
            try:
                base = doc if old is None else json.loads(old)
                expected = line_payload(
                    doc["airport"],
                    doc["stand"],
                    base["layout_id"],
                    base["stand_line"]["template_stops"],
                    old,
                )
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                raise Conflict("invalid_previous_calibration") from exc
            if previous != expected:
                raise Conflict("stand_line_conflict")
        tx.multi()
        if action != "unchanged":
            tx.hset(key, mapping={FIELD: payload, LINE_FIELD: lines})
        elif previous is None:
            tx.hset(key, LINE_FIELD, lines)
        tx.hmget(key, FIELD, LINE_FIELD)
        tx.pttl(key)
        value, ttl = tx.execute()[-2:]
        if value != [payload, lines] or ttl != -1:
            raise RuntimeError("Redis read-back mismatch")
        return action


def publish_cli(folder, replace_sha256=None):
    """Keep the sealed run immutable and return a separate publication receipt."""
    receipt = {"field": FIELD, "result": "error"}
    try:
        key, payload, checksum = load_result(folder)
        if json.loads(payload)["stand_line"].get("schema") != LINE_SCHEMA:
            receipt["error"] = "upgrade_required"
            print(json.dumps(receipt), file=sys.stderr)
            return 2
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ArithmeticError,
        cv.error,
        RecursionError,
    ):
        receipt["error"] = "invalid_run"
        code = 2
    else:
        receipt.update(key=key, sha256=checksum)
        code = _publish(receipt, payload, replace_sha256)
    print(
        json.dumps(receipt, separators=(",", ":")),
        file=sys.stderr if code else sys.stdout,
    )
    return code


def _publish(receipt, payload, replace_sha256):
    try:
        import redis
        from redis.backoff import NoBackoff
        from redis.retry import Retry
    except ImportError:
        receipt["error"] = "missing_redis_client"
        return 4

    try:
        url = os.environ.get(URL_ENV, "")
        parts = urlsplit(url)
        if (
            parts.scheme not in ("redis", "rediss", "unix")
            or parts.query
            or parts.fragment
        ):
            raise ValueError
        if parts.scheme == "unix":
            if not parts.path.startswith("/") or parts.netloc:
                raise ValueError
        elif not parts.hostname or not re.fullmatch(r"/[0-9]+|/?", parts.path):
            raise ValueError
        with redis.Redis.from_url(
            url,
            socket_connect_timeout=3,
            socket_timeout=3,
            retry=Retry(NoBackoff(), 0),
            decode_responses=False,
        ) as client:
            receipt["result"] = store(client, receipt["key"], payload, replace_sha256)
        return 0
    except Conflict as e:
        receipt["error"] = str(e)
        return 5
    except redis.WatchError:
        receipt["error"] = "concurrent_change_or_disconnect"
        return 4
    except (ValueError, TypeError):
        receipt["error"] = "invalid_redis_url"
        return 4
    except (redis.RedisError, OSError, RuntimeError):
        # A lost acknowledgement does not prove that the server did not commit.
        # Never include connection details, credentials or the payload in errors.
        receipt["error"] = "redis_unconfirmed"
        return 4


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run",
        required=True,
        type=Path,
        help="Directory with run.json and calibration.json",
    )
    parser.add_argument(
        "--replace-sha256",
        help="Allow replacement only if the previous raw value matches this SHA-256",
    )
    args = parser.parse_args(argv)
    if args.replace_sha256 is not None and not re.fullmatch(
        "[a-f0-9]{64}", args.replace_sha256
    ):
        parser.error("Expected 64 lowercase hexadecimal digits for --replace-sha256")
    return publish_cli(args.run, args.replace_sha256)


if __name__ == "__main__":
    sys.exit(main())
