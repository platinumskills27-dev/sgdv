set -eu
for a in 1 2 3 4;do
 python3 "$L/scan.py" snapshot
 if python3 "$L/inventory.py" snapshot >"$L/output"; then
 tail -4 "$L/output"
 python3 "$L/build.py"
 exit 0
 fi
 sleep 4
done
exit 1
