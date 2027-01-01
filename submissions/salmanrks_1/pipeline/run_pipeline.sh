#!/usr/bin/env bash
# The pipeline of the decoder, called from the submission directory:
#   pipeline/run_pipeline.sh train    <data_dir>   trains the networks and prepares the numbers of the circuit: models/
#   pipeline/run_pipeline.sh generate <session>    writes rtl/gen/<session>/ and the read-out constants of submission.json
#   pipeline/run_pipeline.sh all      <data_dir>   both, for the three sessions
#   pipeline/run_pipeline.sh score    <data_dir>   R2 of the integer model on the test block
# Needs Python with numpy and torch (NEAT_PYTHON, else python3). CPU only, one thread per network, at most two networks side by side.
set -euo pipefail
B="$(cd "$(dirname "$0")/.." && pwd)"
PY="${NEAT_PYTHON:-python3}"
# the same sums in the same order on every run and on every computer with AVX2
export CUDA_VISIBLE_DEVICES="" PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export ATEN_CPU_CAPABILITY=avx2 MKL_CBWR=AVX2 MKL_ENABLE_INSTRUCTIONS=AVX2 ONEDNN_MAX_CPU_ISA=AVX2 OPENBLAS_CORETYPE=Haswell
run() { "$PY" -u "$B/pipeline/$1.py" "${@:2}"; }
case "${1:-}" in
  train)
    D="${2:?usage: run_pipeline.sh train <data_dir>}"; M="$B/models"
    mkdir -p "$M"
    run train_main "$D" front "$M/front.pt" "$M/front.npz"                  # 1. the front
    run train_main "$D" stacks "$M/front.pt" "$M/main.npz" & P=$!           # 2. the main part behind it
    run train_rec "$D" "$M/front.npz" "$M/first.npz" || { kill $P; exit 1; }   # 3. a first recurrent part
    wait $P
    run train_rec "$D" "$M/front.npz" "$M/first.npz" "$M/recurrent.npz"     # 4. the recurrent part behind the input layer of the first one
    run readout "$D"                                                        # 5. read-outs of 5 bits, widths of the words
    run order "$D" ;;                                                       # 6. order of the units
  generate) run generate "${2:?usage: run_pipeline.sh generate <session>}" ;;
  all)
    bash "$0" train "${2:?usage: run_pipeline.sh all <data_dir>}"
    for S in indy_20160622_01 indy_20160630_01 indy_20170131_02; do bash "$0" generate "$S"; done ;;
  score) run score "${@:2}" ;;
  *) echo "usage: $0 train <data_dir> | generate <session> | all <data_dir> | score <data_dir>"; exit 2 ;;
esac
