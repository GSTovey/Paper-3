#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="/mnt/data/zcx/paper3/code/evaluation/g2-a4:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/evaluation:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/models"
exec >"/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z/all-complete.log" 2>&1
trap 'printf "%s\n" "$?" >"/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z/all-complete.exit"' EXIT
while [[ ! -s "/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z/sealed-opening.exit" ]]; do sleep 30; done
[[ $(<"/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z/sealed-opening.exit") == 0 ]]
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/code/evaluation/g2-a4/paper3_g2_a4_closeout.py --run /mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/code/evaluation/g2-a4/paper3_g2_a4_collect.py --run /mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z
