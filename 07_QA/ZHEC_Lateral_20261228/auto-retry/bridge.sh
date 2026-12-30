set -euo pipefail
[[ $1 =~ ^[0-9]{4}$ && $2 =~ ^[0-9]{4}$ ]]
((10#$1 + 1 == 10#$2))
exec "$HOME/.local/bin/wellocean" "bash -s -- $1 $2" <<'REMOTE'
set -euo pipefail
cd ~/mingqi_workspace/VDGS
root=/dev/shm/ZHEC_Lateral_20261228
for ((j=0;j<700;j++)); do
  test ! -d "$root/work/$2"
  if test -f "$root/$1/layer.ok" && test -f "$root/$1/rgb.ok"; then
    test ! -e "$root/work/$1/verified.json"
    echo "Both stages of $1 finished. Starting $2 under the original worker lock."
    exec bash 06_Scripts/airports/ZHEC_Lateral/worker.sh "$2"
  fi
  sleep .25
done
exit 1
REMOTE
