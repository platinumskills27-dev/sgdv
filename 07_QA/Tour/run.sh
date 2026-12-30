set -eu
for k in 0 1 2; do
 ends=(0160 0480 0640)
 until test -s 07_QA/Tour/clean/${ends[$k]}.jpg; do sleep 2; done
 02_Tools/tour-env/bin/python 06_Scripts/encode_tour.py "$k"
done
