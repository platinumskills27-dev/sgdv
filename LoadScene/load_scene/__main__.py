import argparse
import json
import os
import signal

from redis import Redis

from .config import Settings
from .service import LoadScene


def main():
    parser = argparse.ArgumentParser(description="VDGS Load Scene")
    parser.add_argument("--mode", required=True, choices=("test", "runtime"))
    parser.add_argument("--data-dir", required=True)
    parser.add_argument(
        "--redis-url",
        default=os.environ.get("VDGS_REDIS_URL", "redis://localhost:6379/0"),
    )
    args = parser.parse_args()
    cfg = Settings.load(args.data_dir, args.mode)
    with Redis.from_url(
        args.redis_url,
        decode_responses=True,
        socket_timeout=2,
        socket_connect_timeout=2,
    ) as client:
        app = LoadScene(cfg, client)
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: app.stop.set())
        result = app.run()
        if result:
            print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
