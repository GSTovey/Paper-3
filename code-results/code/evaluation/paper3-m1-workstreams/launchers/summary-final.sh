#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/evaluation:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/models"
exec >"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/summary-final.log" 2>&1
trap 'printf "%s\n" "$?" >"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/summary-final.exit"' EXIT
while [[ ! -s "/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/relative.exit" ]]; do sleep 30; done
[[ $(<"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/relative.exit") == 0 ]]
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source/summarize_m1_workstreams.py --base /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-prime-20261120T083542Z --run /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z --final
