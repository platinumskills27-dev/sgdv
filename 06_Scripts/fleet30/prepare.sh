set -e
export JOB=$1 ID=$(printf "%02d" "$1")
p=06_Scripts/fleet30
q=07_QA/Fleet30/$ID
mkdir -p "$q" 08_Exports/Fleet30/$ID
if [[ ! -f $q/case ]]; then
 for i in 0 1 2 3; do
  export ATTEMPT=$i
  if bash $p/go.sh export >$q/export$i.log 2>&1 && bash $p/go.sh clearance >$q/clear$i.log 2>&1; then break; fi
 done
fi
test -s "$q/case"
cp "$q/params.json" 08_Exports/Fleet30/$ID/gt.json
touch "$q/ready"
