#!/usr/bin/env bash
set -euo pipefail
run="$(cd -- "$(dirname -- "$0")" && pwd)"
base=/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-prime-20261120T083542Z
python=/mnt/data/lzq/LuaN1aoAgent/venv/bin/python
export CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$run/source/evaluation:$run/source/models"
exec >"$run/threshold.log" 2>&1
trap 'printf "%s\n" "$?" >"$run/threshold.exit"' EXIT
"$python" "$run/source/evaluation/paper3_m1_threshold_audit.py" --base "$base" --out "$run"
"$python" "$run/source/evaluation/test_m1_stratified_tail.py"
