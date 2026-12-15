#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/evaluation:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/source/models:/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/cpu-source"
exec >"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/acceptance.log" 2>&1
trap 'printf "%s\n" "$?" >"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/acceptance.exit"' EXIT
while [[ ! -s "/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/closeout.exit" ]]; do sleep 30; done
[[ $(<"/mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/closeout.exit") == 0 ]]
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source/audit_m1_cpu_results.py --run /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source/complete_m1_workstreams.py --run /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z
/mnt/data/lzq/LuaN1aoAgent/venv/bin/python /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/recovery-source/collect_m1_workstream_results.py --run /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z --destination /mnt/data/zcx/paper3/data/results/main-experiments/paper3-m1-20261123T090709Z/result-mapping
