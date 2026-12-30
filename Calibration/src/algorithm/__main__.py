"""Solve one calibration or publish a previously completed run to Redis."""

import argparse
import sys


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("auto", "manual", "publish", "upgrade", "v2"))
    args = p.parse_args(sys.argv[1:2])
    if args.mode == "auto":
        from .automatic import main as solve
    elif args.mode == "manual":
        from .manual import main as solve
    elif args.mode == "v2":
        from .trial_v2 import main as solve
    elif args.mode == "upgrade":
        from .upgrade import main as solve
    else:
        from .redis_output import main as solve
    return solve(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
