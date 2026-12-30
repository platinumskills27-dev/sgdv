set -e
p=06_Scripts/fleet30
for JOB in $(seq 1 30);do
 export JOB ID=$(printf "%02d" "$JOB")
 q=07_QA/Fleet30/$ID
 if [[ -e $q/laser.ok ]];then continue;fi
 while [[ ! -f $q/ready ]];do sleep 4;done
 echo "scan $ID $(date)"
 bash $p/start.sh >$q/laser.log 2>&1
 bash $p/video.sh laser >>$q/laser.log 2>&1
 bash $p/go.sh validate >$q/validation.log 2>&1
 touch $q/laser.ok
done
