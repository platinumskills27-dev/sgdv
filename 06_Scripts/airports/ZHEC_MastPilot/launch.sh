set -euo pipefail
P=06_Scripts/airports/ZHEC_MastPilot
R=/dev/shm/ZHEC_MastPilot_20261228
sha256sum "$P"/*.py "$P"/*.sh "$P"/*.json > "$P"/worker.sha256
tar cf - "$P"/*.py "$P"/*.sh "$P"/*.json "$P"/worker.sha256 | wellocean "set -eu;cd ~/mingqi_workspace/VDGS; tar xmf -; sha256sum --quiet -c $P/worker.sha256; mkdir -p $R; cp $P/planned.json $R/locked.json;cp $P/mounts.json $R/; (cd $R;sha256sum locked.json mounts.json >lock.sha256); bash $P/worker.sh 0001"
