set -euo pipefail
cd ~/mingqi_workspace/VDGS
p=06_Scripts/airports/ZHEC1200
files=()
for f in aircraft.blend donors.py base.py mast.py background.py export.py clearance.py render_gpu.py scan.py validate.py inspect_rays.py precision.py certify.py go.sh pipeline.sh run.sh start.sh video.sh worker.sh planned.json mounts.json; do files+=("$p/$f");done
sha256sum "${files[@]}" > "$p/worker.sha256"
tar cf - "${files[@]}" "$p/worker.sha256" | wellocean 'set -eu; cd ~/mingqi_workspace/VDGS && tar xmf -; sha256sum -c 06_Scripts/airports/ZHEC1200/worker.sha256'
