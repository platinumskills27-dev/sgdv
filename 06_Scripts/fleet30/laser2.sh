set -e
p=06_Scripts/fleet30
for JOB in $(seq 1 30);do
 export JOB ID=$(printf "%02d" "$JOB")
 q=07_QA/Fleet30/$ID
 if [[ -e $q/layer.ok ]];then continue;fi
 while [[ ! -s $q/layer.npz ]];do sleep 3;done
 echo "scan $ID $(date)"
 bash $p/start.sh >$q/laser.log 2>&1
 bash $p/video.sh laser >>$q/laser.log 2>&1
 bash $p/go.sh validate >$q/validation.log 2>&1
 bash $p/go.sh inspect_rays >$q/secondary.log 2>&1
 bash $p/go.sh precision >$q/precision.log 2>&1
 touch $q/layer.ok
done
