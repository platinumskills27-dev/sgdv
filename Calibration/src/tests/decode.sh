#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
here=$PWD
decoder=$here/../output/bin/decode
dest=$here/../output/cache/$1
mkdir -p "$dest"
cd ../../08_Exports/Fleet30/"$1"
sha256sum OT128.pcap angles.csv fire.csv "$decoder" > "$dest/hash.tmp"
if cmp -s "$dest/hash.tmp" "$dest/hash" && test -s "$dest/frames.bin"; then exit 0; fi
"$decoder" "$dest/frames.tmp" > "$dest/decode.log" 2>&1
mv "$dest/frames.tmp" "$dest/frames.bin"
mv "$dest/hash.tmp" "$dest/hash"
tail -1 "$dest/decode.log"
