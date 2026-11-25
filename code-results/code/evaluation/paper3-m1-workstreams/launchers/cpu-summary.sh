#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/evaluation:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/models:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/cpu-source"
exec >"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/cpu-summary.log" 2>&1
trap 'printf "%s\n" "$?" >"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/cpu-summary.exit"' EXIT
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source/summarize_m1_cpu_diagnostics.py --base /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-prime-20261120T083542Z --run /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z
