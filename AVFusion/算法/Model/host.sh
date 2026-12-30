#!/usr/bin/env bash
set -euo pipefail
# Resolve the operator-provisioned data directory on each invocation.
base=$(wellocean 'for d in /data/AVFusion /data/AVFusion~; do if test -d "$d" && test -O "$d" && test -w "$d" && ! test -L "$d"; then echo "$d"; fi; done' </dev/null)
case "$base" in
  /data/AVFusion|/data/AVFusion~) ;;
  *) echo "Expected exactly one writable AVFusion directory under /data" >&2; exit 1 ;;
esac
exec wellocean "cd '$base' && $*"
