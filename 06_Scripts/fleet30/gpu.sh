set -e
p=06_Scripts/fleet30
for JOB in $(seq 1 30);do
 export JOB ID=$(printf "%02d" "$JOB")
 q=07_QA/Fleet30/$ID
 if [[ -e $q/rgb.ok ]]; then continue; fi
 while [[ ! -f "$q/ready" ]];do sleep 3;done
 echo "render $ID $(date)"
 bash $p/go.sh render >$q/render.log 2>&1
 bash $p/video.sh rgb >$q/encode.log 2>&1
 touch $q/rgb.ok
done
