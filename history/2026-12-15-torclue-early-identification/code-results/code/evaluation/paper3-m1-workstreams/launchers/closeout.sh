#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/evaluation:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/models:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/cpu-source"
exec >"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/closeout.log" 2>&1
trap 'printf "%s\n" "$?" >"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/closeout.exit"' EXIT
for stage in summary-final g2-m1 g3-m1 g4; do
  while [[ ! -s "/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/$stage.exit" ]]; do sleep 30; done
  [[ $(<"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/$stage.exit") == 0 ]]
done
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source/summarize_m1_cpu_diagnostics.py --base /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m0-prime-20261120T083542Z --run /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source/collect_m1_workstream_results.py --run /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z --destination /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/result-mapping
