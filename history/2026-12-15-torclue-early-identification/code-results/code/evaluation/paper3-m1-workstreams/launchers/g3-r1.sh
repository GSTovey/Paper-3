#!/usr/bin/env bash
set -euo pipefail
run="$(cd -- "$(dirname -- "$0")" && pwd)"
root=/mnt/data/zcx/paper3
base="$root/data/results/main-experiments/paper3-m0-prime-20261120T083542Z"
out="$root/data/results/diagnostics/$(basename "$run")-g3-r1"
python=/mnt/data/lzq/LuaN1aoAgent/venv/bin/python
export CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$run/source/evaluation:$run/source/models:$run/cpu-source"
exec >"$run/g3-r1.log" 2>&1
trap 'printf "%s\n" "$?" >"$run/g3-r1.exit"' EXIT
"$python" "$run/cpu-source/run_rq2_observer_r1.py" --base "$base" --out "$out-m0-prime"
printf '0\n' > "$run/g3-r1-m0.exit"
while [[ ! -s "$run/train.exit" ]]; do sleep 30; done
[[ $(<"$run/train.exit") == 0 ]]
"$python" "$run/cpu-source/run_rq2_observer_r1.py" --base "$base" --out "$out-m1" --g1 "$run"
