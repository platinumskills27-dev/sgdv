"""Populate stand_line.json for every stand without manufacturing calibration results."""

import argparse
import json
from collections import Counter

from algorithm.common import require
from algorithm.redis_output import (
    FIELD,
    LINE_FIELD,
    Conflict,
    line_payload,
    read_persistent,
)
from algorithm.runtime.calibrate import AIRPORT_SCENES, library_path


def templates(airports):
    for airport in airports:
        library = json.loads(library_path(airport).read_bytes())
        require(
            library["unit"] == "m"
            and library["source"]["scene"] == AIRPORT_SCENES[airport]
            and library["stands"],
            "Invalid stand library",
        )
        for stand, ref in library["stands"].items():
            layout_id = ref["layout_id"]
            layout = library["layouts"][layout_id]
            require(
                layout["centerline_start_m"] == [0, 0]
                and layout["centerline_direction"] == [1, 0],
                "Unsupported centerline",
            )
            yield airport, stand, layout_id, layout["stop_lines"]


def populate(client, entries, *, write=False):
    """Preflight all keys before inserting missing fields. Never replace a catalog."""
    keys = {}
    counts = {}
    for airport, stand, layout, rows in entries:
        key = f"vdgs:calibration:{airport}:{stand}"
        require(key not in keys, "Duplicate stand")
        keys[key] = (airport, stand, layout, rows)
        stats = counts.setdefault(airport, Counter())
        stats["stands"] += 1
        stats["stops"] += len(rows)
    require(keys, "Empty stand catalog")
    with client.pipeline() as tx:
        tx.watch(*keys)
        expected = {}
        changes = {}
        for key, entry in keys.items():
            calibration, previous = read_persistent(tx, key)
            data = line_payload(*entry, calibration)
            if previous is not None and previous != data:
                raise Conflict(f"{key} has a different catalog")
            if previous is None:
                changes[key] = data
            expected[key] = [calibration, data]
            stats = counts[entry[0]]
            stats[json.loads(data)["measurement_source"]] += 1
        if write:
            tx.multi()
            for key, data in changes.items():
                tx.hset(key, LINE_FIELD, data)
            for key in keys:
                tx.hmget(key, FIELD, LINE_FIELD)
                tx.pttl(key)
            result = iter(tx.execute()[len(changes) :])
            for key, pair in expected.items():
                if next(result) != pair or next(result) != -1:
                    raise RuntimeError(f"Read-back mismatch for {key}")
    return {"write": write, "new_fields": len(changes), "airports": counts}


def main():
    import redis

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socket", required=True, help="Redis Unix socket, database 0")
    parser.add_argument(
        "--airport", choices=sorted(AIRPORT_SCENES), help="Default: all"
    )
    parser.add_argument("--write", action="store_true", help="Insert after preflight")
    args = parser.parse_args()
    airports = [args.airport] if args.airport else sorted(AIRPORT_SCENES)
    with redis.Redis(unix_socket_path=args.socket, socket_timeout=10) as client:
        report = populate(client, templates(airports), write=args.write)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
