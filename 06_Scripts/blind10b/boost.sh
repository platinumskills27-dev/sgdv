set -eu
cd ~/mingqi_workspace/VDGS
source <(sed '/^for n in /,$d' 06_Scripts/blind10b/pipeline.sh)
for n in 3 5 7 9; do
 check=$(printf '%02d' "$((n-2))")
 if [[ -e $base/$check/rgb.ok || ! -e $base/$(printf '%02d' "$n")/ready ]];then continue;fi
 if (( $(df --output=avail -B1 .|tail -1) < 7000000000 )); then exit 1;fi
 run "$n" rgb
done
