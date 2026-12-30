set -euo pipefail
cd ~/mingqi_workspace/VDGS
p=06_Scripts/airports/ZHEC_Lateral
files=("$p"/README.md "$p"/offsets.csv "$p"/*.py "$p"/*.sh "$p"/planned.json "$p"/mounts.json)
sha256sum "${files[@]}" > "$p/worker.sha256"
tar cf - "${files[@]}" "$p/worker.sha256" | wellocean 'set -eu; cd ~/mingqi_workspace/VDGS; tar xmf -; sha256sum --quiet -c 06_Scripts/airports/ZHEC_Lateral/worker.sha256'
