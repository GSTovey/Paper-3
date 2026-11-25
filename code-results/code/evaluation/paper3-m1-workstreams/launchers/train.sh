#!/usr/bin/env bash
set -euo pipefail
run="$(cd -- "$(dirname -- "$0")" && pwd)"
base=/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-prime-20261120T083542Z
python=/mnt/data/lzq/LuaN1aoAgent/venv/bin/python
export CUDA_VISIBLE_DEVICES=0 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$run/source/evaluation:$run/source/models"
exec >"$run/train.log" 2>&1
trap 'printf "%s\n" "$?" >"$run/train.exit"' EXIT
"$python" "$run/source/evaluation/run_m1_protocol.py" --base "$base" --run "$run" --phase smoke
"$python" "$run/source/evaluation/run_m1_protocol.py" --base "$base" --run "$run" --phase primary
