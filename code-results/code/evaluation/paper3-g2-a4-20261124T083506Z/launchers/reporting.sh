#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
exec >"/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z/reporting.log" 2>&1
trap 'printf "%s\n" "$?" >"/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z/reporting.exit"' EXIT
while [[ ! -s "/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z/all-complete.exit" ]]; do sleep 30; done
[[ $(<"/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z/all-complete.exit") == 0 ]]
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/code/evaluation/g2-a4/paper3_g2_a4_report.py --run /mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/code/evaluation/g2-a4/paper3_g2_a4_collect.py --run /mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z
