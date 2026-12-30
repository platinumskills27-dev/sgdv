#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cd -- "$here/../.."
export PYTHONUTF8=1
b=${BLENDER:-}
if [[ -z $b ]]; then
 for exe in 02_Tools/blender-4.5.18*/blender 02_Tools/blender-4.5*/blender "$(command -v blender || true)"; do
  if [[ -x $exe ]]; then b=$exe; break; fi
 done
fi
[[ -x $b ]] && "$b" --version | grep '^Blender 4\.5\.' >/dev/null || { echo '请将 BLENDER 指向 Blender 4.5 LTS 可执行文件'; exit 1; }
base=PEK_332_Cycles.blend
entry=PEK_Fleet_81.blend
src=05_Models
if [[ -f $src/Grounded/$base && -f $src/Grounded/$entry ]]; then src+=/Grounded; fi
mode=${1:-build}
suffix=${2:-}
[[ $suffix =~ ^(_v[0-9]+)?$ ]] || exit 2
paths(){
 work=05_Models/Signs$suffix
 qa=07_QA/signs$suffix
 images=08_Exports/Signs$suffix
 scripts=06_Scripts/signs$suffix
 export SIGNS_SUFFIX="$suffix"
}
paths
if [[ $mode = open ]]; then
 [[ -f $work/$entry && -f $work/$base ]] || exit 1
 exec "$b" --factory-startup --disable-autoexec "$PWD/$work/$entry"
fi
if [[ $mode = build && ! -f $src/$base && -e $work/$entry ]]; then mode=check; fi
if [[ $mode = build ]]; then
 [[ -f $src/$entry && -f $src/$base ]]
 n=1
 while [[ -e $work || -e $qa || -e $images || ( -n $suffix && -e $scripts ) ]]; do
  ((++n)); printf -v suffix '_v%02d' "$n"; paths
 done
 if [[ -n $suffix ]]; then mkdir "$scripts"; cp -- "$here"/*.py "$here"/run.sh "$scripts/"; fi
 mkdir -p "$work" "$qa" "$images"
 sha256sum "$src/$base" "$src/$entry" > "$qa/source.sha256"
 cp -p -- "$src/$base" "$src/$entry" "$work/"
elif [[ $mode != check ]]; then echo 'run.sh [build|check|open] [_v02]';exit 1; fi
unset SIGNS_DRY CHECK_DIR
run_blender(){
 local script=$1 file=${2:-$entry} log="$qa/${1}_$PHASE.log"
 echo "$work  $PHASE  $script"
 "$b" -b --factory-startup --disable-autoexec --python-exit-code 2 "$PWD/$work/$file" -P "$scripts/$script.py" > "$log" 2>&1 || { tail -20 "$log"; exit 1; }
}
if [[ $mode = build ]]; then
 export PHASE=before
 for py in state structure neighbors plan visual render review; do run_blender "$py"; done
 run_blender fix "$base"
fi
export PHASE=after
if [[ $mode = check ]]; then
 [[ -f $qa/mapping.json && -f $qa/state_before.json ]] || { echo '缺少该版本原始测量记录，未修改模型';exit 1; }
 # Verification is read-only for the models. Preserve prior reports and measurements.
 export CHECK_DIR="$(mktemp -d "$PWD/$qa/recheck-XXXXXXXX")"
 cp "$qa"/{mapping,plan,built,near,state_before}.json "$CHECK_DIR/"
 qa="$CHECK_DIR"
fi
for py in state verify neighbors; do run_blender "$py"; done
if [[ $mode = check ]]; then cat "$qa/verification.json"; exit; fi
for n in neighbors neighbor_samples structures; do cmp "$qa/$n.csv" "$qa/${n}_after.csv"; done
for py in render review; do run_blender "$py"; done
sha256sum -c "$qa/source.sha256"
sha256sum "$work/$base" "$work/$entry" > "$qa/output.sha256"
python3 "$scripts/report.py"
echo "完成 $qa/report.md"
