set -e
p=06_Scripts/fleet30
for JOB in $(seq 1 30); do
 export JOB ID=$(printf "%02d" "$JOB")
 q=07_QA/Fleet30/$ID
 while [[ ! -e $q/laser.ok ]];do sleep 5;done
 if [[ ! -s $q/secondary.json ]];then bash $p/go.sh inspect_rays >$q/secondary.log 2>&1;fi
 python3 - "$q" <<'PY'
import json,sys,csv
from pathlib import Path
q=Path(sys.argv[1])
data=json.load(open(q/'secondary.json'));n=len(list(csv.DictReader(open(q/'rays.csv'))))
bad=[v for v in data if not v[4] or v[4][-1][0]!=v[1] or abs(v[4][-1][3]-float(v[3]))>.15]
print(q.name,n,len(data),len(bad),bad[:3])
PY
done
