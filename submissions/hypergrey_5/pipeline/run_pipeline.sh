#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
pipeline="$root/pipeline"
workspace="$root/models"
python="${NEAT_PYTHON:-python3}"
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
if [[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]]; then
  export ATEN_CPU_CAPABILITY=avx2 MKL_CBWR=AVX2 MKL_ENABLE_INSTRUCTIONS=AVX2
  export ONEDNN_MAX_CPU_ISA=AVX2 OPENBLAS_CORETYPE=Haswell
fi

case "${1:-}" in
  train)
    data="$(cd "${2:?masked recording directory required}" && pwd)"
    "$python" "$pipeline/core/verify_mask.py" "$data"
    mkdir "$workspace"
    cp -R "$pipeline/core/upstream" "$workspace/upstream"
    upstream_pipeline="$workspace/upstream/pipeline/run_pipeline.sh"
    bash "$upstream_pipeline" train "$data"
    for session in indy_20160622_01 indy_20160630_01 indy_20170131_02; do
      bash "$upstream_pipeline" generate "$session"
    done
    bash "$pipeline/core/train_memories.sh" e5 "$data" "$workspace/memory"
    bash "$pipeline/core/train_memories.sh" teacher "$data" "$workspace/memory"
    "$python" "$pipeline/core/fit_core.py" --data "$data" \
      --upstream-code "$pipeline/core/upstream/pipeline" \
      --upstream-models "$workspace/upstream/models" --e5 "$workspace/memory/multihorizon.npz" \
      --adapter "$workspace/memory/multihorizon-adapter.npz" --out "$workspace/core"
    bash "$pipeline/train_remaining.sh" "$data" "$workspace"
    ;;
  generate)
    if [[ ! -f "$workspace/images/affine.json" ]]; then
      printf '%s\n' "Run a complete masked training pass before generating configuration files." >&2
      exit 2
    fi
    "$python" "$pipeline/emit/export.py" --root "$root" --core "$workspace/headers/core" \
      --heads "$workspace/headers/heads" --images "$workspace/images" --affine "$workspace/images/affine.json" \
      --session "${2:?session required}"
    ;;
  *)
    printf '%s\n' "usage: $0 train <masked-data> | generate <session>" >&2
    exit 2
    ;;
esac
