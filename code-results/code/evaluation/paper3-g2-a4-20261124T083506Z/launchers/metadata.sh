#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="/mnt/data/zcx/paper3/code/evaluation/g2-a4:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/evaluation:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/models"
exec >"/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z/metadata.log" 2>&1
trap 'printf "%s\n" "$?" >"/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z/metadata.exit"' EXIT
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python -c 'from pathlib import Path;from paper3_g2_a4_sealed import collect_metadata;collect_metadata(Path("/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-prime-20261120T083542Z"),Path("/mnt/data/zcx/paper3/data/results/diagnostics/paper3-g2-a4-20261124T083506Z"))'
