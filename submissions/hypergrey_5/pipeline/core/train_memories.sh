#!/usr/bin/env bash
# Train the deployed E5 branch or the teacher-only adaptive E3 branch.
set -eu

stage_dir="$(cd "$(dirname "$0")" && pwd)"
python="${NEAT_PYTHON:-python3}"
data="${2:?masked recording directory required}"
out="${3:?output directory required}"
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
mkdir -p "$out"

case "${1:-}" in
  e5)
    "$python" -u "$stage_dir/train_multihorizon.py" "$data" "$out/multihorizon.pt" \
      --E 5 --h 112 --sparse .78 --seed 173 --steps 2200 --batch 16
    "$python" -u "$stage_dir/upstream/pipeline/mem_convert.py" "$out/multihorizon.pt" "$data" "$out/multihorizon.npz"
    ;;
  teacher)
    "$python" -u "$stage_dir/train_multihorizon.py" "$data" "$out/multihorizon-fast.pt" \
      --E 3 --h 88 --sparse .80 --seed 809 --steps 1700 --batch 12 --kernels 0 2 4 7
    "$python" -u "$stage_dir/adapt_projection.py" "$out/multihorizon-fast.pt" "$data" \
      "$out/multihorizon-adapter.npz" --steps 600 --batch 10
    ;;
  *)
    printf '%s\n' "usage: $0 {e5|teacher} <masked-data> <out>" >&2
    exit 2
    ;;
esac
