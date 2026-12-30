set -euo pipefail
cd ~/mingqi_workspace/VDGS
q=07_QA/Blind10B
sha256sum -c $q/lock.sha256
[ "$(df --output=avail -B1 .|tail -1)" -gt 23000000000 ]
for phase in prep layer rgb cert; do
 (set +e
 if [[ "$phase" == cert ]];then python3 -u 06_Scripts/blind10b/certify.py
 else bash 06_Scripts/blind10b/pipeline.sh "$phase";fi
 status=$?
 echo "$status" >$q/$phase.exit
 exit "$status") >"$q/$phase.log" 2>&1 &
 echo "$!" >"$q/$phase.pid"
done
wait
