set -e
p=06_Scripts/airports/ZHEC_MastPilot
o=/dev/shm/ZHEC_MastPilot_20261228/work/$ID
q=/dev/shm/ZHEC_MastPilot_20261228/$ID
cp 02_Tools/hesai/correction/angle*/OT128_A*csv $o/angles.csv
cp 02_Tools/hesai/correction/fire*/OT128_F*csv $o/fire.csv
pids=()
for i in 0 150 300 450 600 750; do bash $p/run.sh scan.py $i $((i+150)) >$q/scan$i.log 2>&1 & pids+=($!); done
for pid in "${pids[@]}"; do wait "$pid"; done
python3 - <<'PY'
import struct,shutil,pathlib,os
ID=os.environ["ID"]
with open(f'/dev/shm/ZHEC_MastPilot_20261228/work/{ID}/OT128.pcap','wb') as f:
 f.write(struct.pack('<IHHIIII',0xa1b2c3d4,2,4,0,0,65535,1))
 for k in range(0,900,150):
  p=pathlib.Path(f'/dev/shm/ZHEC_MastPilot_20261228/{ID}/segment{k:03d}')
  assert p.stat().st_size==150*900*880
  with p.open('rb') as src:shutil.copyfileobj(src,f)
PY
