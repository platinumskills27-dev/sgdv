set -e
p=06_Scripts/pilot
o=08_Exports/Pilot_A380_G518
q=07_QA/Pilot518
cp 02_Tools/hesai/correction/angle*/OT128_A*csv $o/angles.csv
cp 02_Tools/hesai/correction/fire*/OT128_F*csv $o/fire.csv
gcc -O3 -shared -fPIC $p/packet.c -o $p/packet.so
for i in 0 150 300 450 600 750; do bash $p/run.sh scan.py $i $((i+150)) >$q/scan$i.log 2>&1 & done
wait
python3 - <<'PY'
import struct,shutil,pathlib
with open('08_Exports/Pilot_A380_G518/OT128.pcap','wb') as f:
 f.write(struct.pack('<IHHIIII',0xa1b2c3d4,2,4,0,0,65535,1))
 for k in range(0,900,150):
  p=pathlib.Path(f'07_QA/Pilot518/segment{k:03d}')
  assert p.stat().st_size==150*900*880
  with p.open('rb') as src:shutil.copyfileobj(src,f)
PY
