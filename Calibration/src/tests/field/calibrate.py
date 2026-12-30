"""Legacy combined command. Prefer python -m algorithm manual and python -m tests.validation."""

import sys

from algorithm.manual import (
    acquire,
    execute,
    fingerprint,
    parser,
    synchronize,
    transform,
)
from algorithm.manual import main as solve

__all__ = [
    "acquire",
    "execute",
    "fingerprint",
    "main",
    "parser",
    "synchronize",
    "transform",
]


def main(argv=None):
    args = parser().parse_args(argv)
    code = solve(argv)
    if code in (0, 3):
        from tests.validation.check import read, verify_files
        from tests.validation.inspect_run import manual_review

        out = args.output
        run = read(out / "run.json")
        manual_review(out, out / "review", run, verify_files(out, run))
    return code


if __name__ == "__main__":
    sys.exit(main())
