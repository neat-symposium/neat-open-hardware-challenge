#!/usr/bin/env bash
set -euo pipefail

export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export PYTHONHASHSEED=0
export PYTHONDONTWRITEBYTECODE=1
export ATEN_CPU_CAPABILITY=avx2 MKL_CBWR=AVX2 MKL_ENABLE_INSTRUCTIONS=AVX2
export ONEDNN_MAX_CPU_ISA=AVX2 OPENBLAS_CORETYPE=Haswell
export CUBLAS_WORKSPACE_CONFIG=:4096:8

B="$(cd "$(dirname "$0")/.." && pwd)"
PY="${NEAT_PYTHON:-python3}"
SESSIONS="indy_20160622_01 indy_20160630_01 indy_20170131_02"

case "${1:-}" in
  train)
    D="${2:?usage: run_pipeline.sh train <data_dir>}"
    "$PY" "$B/pipeline/train.py" --data "$D" --out "$B/models/raw"
    "$PY" "$B/pipeline/hybrid_export.py" \
      "$B/models/raw/snn_c2.npz" "$B/models/raw/fb_net.npz" "$D" "$B/models" \
      --k2 4,8 --s2 0,2 --fb_shifts 0,1,2 --lam 0.35 --recency 3.0 \
      --hp 11 --v_bits 14 --w_bits 10 --null_bins 5000 --null_weight 10.0
    ;;
  generate)
    S="${2:?usage: run_pipeline.sh generate <session>}"
    "$PY" "$B/pipeline/hybrid_gen.py" "$B/models" "$S" "$B/rtl/gen/$S"
    rm -rf "$B/models/parts/$S"
    "$PY" "$B/pipeline/update_submission.py" "$B/submission.json" "$S" "$B/rtl/gen/$S/affine.json"
    ;;
  all)
    "$0" train "${2:?usage: run_pipeline.sh all <data_dir>}"
    for S in $SESSIONS; do
      "$0" generate "$S"
    done
    ;;
  *)
    echo "usage: $0 train <data_dir> | generate <session> | all <data_dir>" >&2
    exit 2
    ;;
esac
