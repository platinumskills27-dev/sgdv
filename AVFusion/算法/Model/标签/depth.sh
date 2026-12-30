#!/usr/bin/env bash
set -eu
v=$HOME/mingqi_workspace/VDGS
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
"$v"/02_Tools/blender-*/blender -b -Y "$v"/05_Models/Signs/PEK_Fleet_81.blend --python-exit-code 1 -P "$PWD/源码/算法/Model/标签/depth.py"
