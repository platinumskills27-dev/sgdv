set -euo pipefail
cd ~/mingqi_workspace/VDGS
umask 077
[[ "$1" =~ ^[0-9]{4}$ ]]
b=/dev/shm/ZHEC_MastPilot_20261228
p=06_Scripts/airports/ZHEC_MastPilot
test "$(findmnt -no FSTYPE -T "$b")" = tmpfs
cd "$b" && sha256sum -c lock.sha256 && cd - >/dev/null
export ID="$1" JOB=$((10#$1))
q=$b/$ID
o=$b/work/$ID
mkdir -p "$q" "$o"
exec 8>"$b/$ID.lock"
flock -w 1500 8
if test -f "$o/verified.json"; then exit 0; fi
test "$(df --output=avail -B1 "$b"|tail -1)" -gt 3000000000
bash "$p/pipeline.sh" "$JOB" prep
bash "$p/pipeline.sh" "$JOB" layer &
laser=$!
bash "$p/pipeline.sh" "$JOB" rgb &
rgb=$!
ret=0
wait "$laser" || ret=1
wait "$rgb" || ret=1
test "$ret" = 0
python3 -u "$p/certify.py"
