set -euo pipefail
cd ~/mingqi_workspace/VDGS
a=06_Scripts/airports/ZHEC_Lateral
wellocean 'set -eu;cd ~/mingqi_workspace/VDGS
a=06_Scripts/airports/ZHEC_Lateral
export PARTS=6
root=$(mktemp -d /dev/shm/check-lateral.XXXXXX)
pids=()
for part in 0 1 2 3 4 5;do
 PART=$part 02_Tools/blender-*/blender -b -Y 05_Models/ZHEC/ZHEC.blend -t 3 --python-exit-code 1 -P "$a/site_check.py" >"$root/$part.log" 2>&1 &
 pids+=($!)
done
failed=0
for pid in "${pids[@]}";do wait "$pid" || failed=1;done
cat "$root"/*.log
if test "$failed" = 0;then
 for part in 0 1 2 3 4 5; do unlink "$root/$part.log"; done
 rmdir "$root"
fi
exit "$failed"' > "$a/remote-sites.log"
python3 - "$a" <<'PY'
import sys,json
from pathlib import Path
a=Path(sys.argv[1])
p=a/'remote-sites.log'
lines=p.read_text().splitlines()
fits=[tuple(l.split()[1:3]) for l in lines if l.startswith('fit ')]
cases=json.loads((a/'planned.json').read_text())
assert len(fits)==118 and set(fits)=={(c['stand'],c['model']) for c in cases.values()}
assert sum(l.startswith('PART_CHECK_OK') for l in lines)==6
with p.open('a') as f:f.write('INSTALLATION_CHECK_OK 118\n')
print('Blender installation checks passed',len(fits))
PY
