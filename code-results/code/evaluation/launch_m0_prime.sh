#!/usr/bin/env bash
set -Eeuo pipefail

stage=$1
run=$2
python=/mnt/data/lzq/LuaN1aoAgent/venv/bin/python
export PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
source_dir="$run/source/evaluation"

case "$stage" in
  prepare|train) ;;
  *) printf 'Unknown stage: %s\n' "$stage" >&2; exit 2 ;;
esac

set -o noclobber
exec >>"$run/${stage}.log" 2>&1
printf '%s\n' "$$" > "$run/${stage}.pid"
status() {
  printf '%s\t%s\t%s\t%s\n' "$(date --iso-8601=seconds)" "$stage" "$1" "$2" >> "$run/status.tsv"
}
finish() {
  local exit_code=$?
  printf '%s\n' "$exit_code" > "$run/${stage}.exit"
  if (( exit_code )); then
    status failed "$exit_code"
  else
    status complete 0
  fi
}
trap finish EXIT
status started "$$"

if [[ "$stage" == prepare ]]; then
  "$python" "$source_dir/paper3_m0_prime_data.py" --run "$run" --workers 12
else
  while [[ ! -s "$run/prepare.exit" ]]; do sleep 15; done
  [[ $(< "$run/prepare.exit") == 0 && -s "$run/snapshot.json" ]]
  "$python" "$source_dir/paper3_m0_prime_capture_qa.py" --run "$run"
  CUDA_VISIBLE_DEVICES=0 "$python" "$source_dir/run_m0_prime.py" --run "$run"
fi
