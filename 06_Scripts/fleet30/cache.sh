set -e
p=06_Scripts/fleet30
for i in $(seq 3 30); do if [[ $i != 10 ]]; then echo $i;fi;done |xargs -P4 -n1 bash -c 'export ID=$(printf "%02d" "$1"); q=07_QA/Fleet30/$ID; bash 06_Scripts/fleet30/run.sh scan.py cache >"$q/layer.log" 2>&1 && touch "$q/cache.ok"' _
