#!/usr/bin/env bash
# The pipeline of the decoder: data -> trained networks -> the files of rtl/gen/<session>/.
#   run_pipeline.sh train    <data_dir>   trains the four parts on the training and validation blocks, then fits one shared
#                                         read-out per session (models/; CPU, one thread, a few hours, no GPU)
#   run_pipeline.sh generate <session>    writes rtl/gen/<session>/ and the session's read-out constants in submission.json
#   run_pipeline.sh all      <data_dir>   both, for the three sessions
# Needs only Python with torch and numpy (NEAT_PYTHON, else python3). The test block is never used.
set -euo pipefail
B="$(cd "$(dirname "$0")/.." && pwd)"
PY="${NEAT_PYTHON:-python3}"
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 SNN_DEVICE=cpu
# the AVX2 settings of the challenge's own pipelines, so that other computers train the same weights (FAQ.md)
export ATEN_CPU_CAPABILITY=avx2 MKL_CBWR=AVX2 MKL_ENABLE_INSTRUCTIONS=AVX2
export ONEDNN_MAX_CPU_ISA=AVX2 OPENBLAS_CORETYPE=Haswell
SESSIONS="indy_20160622_01 indy_20160630_01 indy_20170131_02"
# the spiking networks and the filter bank are doublemlabs' (their recipe, seeds and choice of members, unchanged)
SPIKING=(--H 80 --k1 4,5,6 --k2 4,6,8 --steps 6000 --L 512 --chunks 11 --fit trainval --recency 120000 --clamp_w
         --wd 3e-4 --aug 0.3 --spk_pen 0.005 --spk_target 2 --sparsity 0.75 --sparsity_r 0.75 --grid8 0.85)
SEEDS1=801,802,803 SEEDS2=811,812,813 KEEP1=0 KEEP2=2 BANK=8
# the two memory networks are ours
MEM_A=(--E 6 --h 112 --sparse 0.78 --seed 2)
MEM_B=(--E 8 --h 96 --sparse 0.75 --seed 6)
case "${1:-}" in
  train)
    D="${2:?usage: run_pipeline.sh train <data_dir>}"; M="$B/models"; mkdir -p "$M"
    T="$(mktemp -d "$M/.train.XXXXXXXX")"; trap 'rm -rf -- "$T"' EXIT
    "$PY" "$B/pipeline/snn_train.py" --data "$D" --out "$T/raw1" "${SPIKING[@]}" --seeds "$SEEDS1"
    "$PY" "$B/pipeline/snn_train.py" --data "$D" --out "$T/raw2" "${SPIKING[@]}" --seeds "$SEEDS2"
    "$PY" "$B/pipeline/select_members.py" "$M/members.pt" "$T/raw1/model.pt:$KEEP1" "$T/raw2/model.pt:$KEEP2"
    "$PY" "$B/pipeline/fb_train.py" "$D" --seed "$BANK" --output "$M/fb_net.npz"
    "$PY" "$B/pipeline/mem_train.py" "$D" "$T/a.pt" "${MEM_A[@]}"
    "$PY" "$B/pipeline/mem_train.py" "$D" "$T/b.pt" "${MEM_B[@]}"
    "$PY" "$B/pipeline/mem_convert.py" "$T/a.pt" "$D" "$M/mem_a.npz"
    "$PY" "$B/pipeline/mem_convert.py" "$T/b.pt" "$D" "$M/mem_b.npz"
    "$PY" "$B/pipeline/fit_joint.py" "$D" "$M" ;;
  generate)
    S="${2:?usage: run_pipeline.sh generate <session>}"
    "$PY" "$B/pipeline/gen_joint.py" "$B/models" "$S" "$B/rtl/gen/$S" "$B/submission.json" ;;
  all)
    "$0" train "${2:?usage: run_pipeline.sh all <data_dir>}"
    for S in $SESSIONS; do "$0" generate "$S"; done ;;
  *)
    echo "usage: $0 train <data_dir> | generate <session> | all <data_dir>"; exit 2 ;;
esac
