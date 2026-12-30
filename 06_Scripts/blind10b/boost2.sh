set -eu
cd ~/mingqi_workspace/VDGS
source <(sed '/^for n in /,$d' 06_Scripts/blind10b/pipeline.sh)
while [[ ! -e $base/07/rgb.ok ]]; do sleep 6; done
for n in 6 10; do
 prev=$(printf '%02d' "$((n-2))")
 if [[ -e $base/$prev/rgb.ok ]];then continue;fi
 if (( $(df --output=avail -B1 .|tail -1) < 7000000000 ));then exit 1;fi
 run "$n" rgb
done
