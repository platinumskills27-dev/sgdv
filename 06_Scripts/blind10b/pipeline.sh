set -eu
p=06_Scripts/blind10b
base=07_QA/Blind10B
run(){
 export JOB=$1 ID=$(printf "%02d" "$1")
 q=$base/$ID
 o=$base/work/$ID
 mkdir -p "$q" "$o"
 if [[ "$2" == prep ]];then
  if [[ -e $q/ready ]];then return;fi
  bash $p/go.sh export >$q/export.log 2>&1
  bash $p/go.sh clearance >$q/clear.log 2>&1
  cp "$q/params.json" "$o/gt.json"
  cp 02_Tools/hesai/correction/angle*/OT128_A*csv "$o/angles.csv"
  cp 02_Tools/hesai/correction/fire*/OT128_F*csv "$o/fire.csv"
  touch "$q/ready"
 else
  while [[ ! -e $q/ready ]]; do sleep 3;done
  if [[ -e "$q/$2.ok" ]];then return;fi
  echo "begin $ID $2 $(date)"
  if [[ "$2" == rgb ]];then
   bash $p/go.sh render >$q/render.log 2>&1
   bash $p/video.sh rgb >$q/encode.log 2>&1
  else
   bash $p/run.sh scan.py cache >$q/cache.log 2>&1
   bash $p/start.sh >$q/laser.log 2>&1
   bash $p/video.sh laser >>$q/laser.log 2>&1
   for k in validate inspect_rays precision;do bash $p/go.sh $k >$q/$k.log 2>&1;done
  fi
  touch "$q/$2.ok"
 fi
 echo "done $ID $2 $(date)"
}
for n in {1..10};do run "$n" "$1";done
