#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/opening-source/crash-recovery:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/opening-source:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/evaluation:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/models"
exec >"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/g4-recovery.log" 2>&1
trap 'printf "%s\n" "$?" >"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/g4-recovery.exit"' EXIT
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/opening-source/crash-recovery/validate_sealed_crash_recovery.py --run /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z
