#!/usr/bin/env bash
# The pipeline. The organisers call the two commands of submission.json from the submission directory, on data in which
# the test block is blanked, on a copy without rtl/gen/, models/ and the read-out constants, in a sandbox without
# network (evaluate/regenerate.sh of the challenge).
#   pipeline/run_pipeline.sh train    <data_dir>   trains the network for the three sessions into models/model.json
#   pipeline/run_pipeline.sh generate <session>    writes rtl/gen/<session>/ and the session's read-out constants into
#                                                  submission.json
#   pipeline/run_pipeline.sh all      <data_dir>   both, for the three sessions
# Needs Python with numpy and PyTorch (NEAT_PYTHON, else python3). One CPU thread, no GPU. The structure of this script
# and its settings of the maths libraries are those of the challenge's starter design (Apache-2.0).
set -euo pipefail
B="$(cd "$(dirname "$0")/.." && pwd)"
PY="${NEAT_PYTHON:-python3}"
# one thread, and the AVX2 instructions only: the same sums in the same order on every computer with an Intel processor
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export ATEN_CPU_CAPABILITY=avx2 MKL_CBWR=AVX2 MKL_ENABLE_INSTRUCTIONS=AVX2
export ONEDNN_MAX_CPU_ISA=AVX2 OPENBLAS_CORETYPE=Haswell
case "${1:-}" in
  train)
    "$PY" -u "$B/pipeline/train.py" "${2:?usage: run_pipeline.sh train <data_dir>}" "${@:3}" ;;
  generate)
    "$PY" "$B/pipeline/generate.py" "${2:?usage: run_pipeline.sh generate <session>}" ;;
  all)
    "$0" train "${2:?usage: run_pipeline.sh all <data_dir>}"
    for S in indy_20160622_01 indy_20160630_01 indy_20170131_02; do "$0" generate "$S"; done ;;
  *)
    echo "usage: $0 train <data_dir> [fit=train key=value ...] | generate <session> | all <data_dir>"; exit 2 ;;
esac
