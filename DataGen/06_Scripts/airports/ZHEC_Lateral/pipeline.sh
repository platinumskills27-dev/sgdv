set -eu
p=06_Scripts/airports/ZHEC_Lateral
base=/dev/shm/ZHEC_Lateral_20261228
run(){
 export JOB=$1 ID=$(printf "%04d" "$1")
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
  read -r gate model < <(python3 -c 'import sys,json; z=json.load(open(sys.argv[1]));print(z["stand"],z["model"])' "$o/gt.json")
  if [[ ! -f "$base/static/$gate/complete" || ! -f "$base/static/$model/complete" ]]; then
    [[ "$gate" =~ ^3[0-9][0-9]$ && "$model" =~ ^[AB][a-zA-Z0-9-]+$ ]] || exit 1
    rm -f "$base/static/$gate/complete" "$base/static/$model/complete"
    bash $p/go.sh background >"$q/background.log" 2>&1
  fi
  touch "$q/ready" 
 else
  while [[ ! -e $q/ready ]]; do sleep 3;done
  if [[ -e "$q/$2.ok" ]];then
   # A failed certificate must re-evaluate the same capture, not stale QA.
   if [[ "$2" == layer ]];then
    for k in validate inspect_rays precision;do bash $p/go.sh $k >"$q/$k.log" 2>&1;done
   fi
   return
  fi
  echo "begin $ID $2 $(date)"
  if [[ "$2" == rgb ]];then
   bash $p/run.sh render_gpu.py >$q/render.log 2>&1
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
run "$1" "$2"
