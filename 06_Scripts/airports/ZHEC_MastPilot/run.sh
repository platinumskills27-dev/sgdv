set -e
export PYTHONPATH=$PWD/02_Tools/vdpk OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
02_Tools/blender-*/4.5/python/bin/python3.11 -u 06_Scripts/airports/ZHEC_MastPilot/"$@"
