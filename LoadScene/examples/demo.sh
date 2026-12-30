#!/bin/bash
# Run from the checkout with the Python environment activated.
set -euo pipefail
cd "$(dirname "$0")/.."
demo=$(mktemp -d)
trap 'if [[ -n ${server:-} ]]; then kill "$server" 2>/dev/null || true; wait "$server" || true; fi; rm -r -- "$demo"' EXIT
redis-server --bind 127.0.0.1 --port 0 --unixsocket "$demo/redis.sock" \
    --save '' --appendonly no --dir "$demo" >"$demo/redis.log" &
server=$!
python -m examples.make_demo "$demo/input"
for i in {1..100}; do
    if [[ -S $demo/redis.sock ]]; then break; fi
    sleep 0.02
done
if [[ ! -S $demo/redis.sock ]]; then
    cat "$demo/redis.log" >&2
    exit 1
fi
python -m load_scene --mode test --data-dir "$demo/input" --redis-url "unix://$demo/redis.sock"
