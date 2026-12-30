#!/usr/bin/env bash
# Modified for sparse spiking networks and activity-paced filter banks from KS^2's release (Apache-2.0).
# Modified by Hyper Grey from MASIHA's Apache-2.0 release for two independently trained filters, spiking weight refinement and a joint readout.
# The filter network builds on J.d'Arc's GamAM-MLP (Apache-2.0).
# The pipeline of the hybrid decoder: data -> trained networks -> the files of rtl/gen/<session>/.
#   run_pipeline.sh train    <data_dir>   trains spiking networks and two filter banks on train and validation,
#                                         keeps two of the spiking networks, then fits one joint readout
#                                         (models/; CPU, one thread, about three hours)
#   run_pipeline.sh generate <session>    writes rtl/gen/<session>/ (the shared constants, identical for all
#                                         sessions, with the ROM columns as sky130 cells under NEAT_SYNTH, and the
#                                         session's configuration image) and the session's affine read-out into
#                                         submission.json
#   run_pipeline.sh all      <data_dir>   both, for the three sessions
# Needs only Python with torch and numpy (NEAT_PYTHON, else python3). The test block is never used.
set -euo pipefail
B="$(cd "$(dirname "$0")/.." && pwd)"
PY="${NEAT_PYTHON:-python3}"
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
# Use the challenge baseline's AVX2 settings when training on x86 CPUs.
# The challenge FAQ documents reproducibility differences across processor families.
export ATEN_CPU_CAPABILITY=avx2 MKL_CBWR=AVX2 MKL_ENABLE_INSTRUCTIONS=AVX2
export ONEDNN_MAX_CPU_ISA=AVX2 OPENBLAS_CORETYPE=Haswell
SESSIONS="indy_20160622_01 indy_20160630_01 indy_20170131_02"
K2=4,6,8                                     # leak shifts of the read-out integrators in the networks' training
# 80-neuron members after the open Akshobhya_2 training recipe, with 75 % of the input weights and 75 % of the recurrent
# weights at zero (after MASIHA and IrajPatel's D2) and the last 15 % of the steps on the circuit's weight grid.
TRAIN=(--H 80 --k1 4,5,6 --k2 "$K2" --steps 6000 --L 512 --chunks 11 --fit trainval --recency 120000 --clamp_w
       --wd 3e-4 --aug 0.3 --spk_pen 0.005 --spk_target 2 --sparsity 0.75 --sparsity_r 0.75 --grid8 0.85)
SEEDS1=801,802,803 SEEDS2=811,812,813           # three members per run; the circuit holds member 0 of the first
KEEP1=0 KEEP2=2                                 # run (seed 801) and member 2 of the second (seed 813)
BANK_A=8 BANK_B=21                              # seeds of the filter banks (pipeline/recipe.py)
export SNN_DEVICE=cpu
case "${1:-}" in
  train)
    D="${2:?usage: run_pipeline.sh train <data_dir>}"
    mkdir -p "$B/models"
    stage="$(mktemp -d "$B/models/.train.XXXXXXXX")"
    trap 'rm -rf -- "$stage"' EXIT
    "$PY" "$B/pipeline/snn_train.py" --data "$D" --out "$stage/raw1" "${TRAIN[@]}" --seeds "$SEEDS1"
    "$PY" "$B/pipeline/snn_train.py" --data "$D" --out "$stage/raw2" "${TRAIN[@]}" --seeds "$SEEDS2"
    "$PY" "$B/pipeline/select_members.py" "$stage/members.pt" "$stage/raw1/model.pt:$KEEP1" "$stage/raw2/model.pt:$KEEP2"
    "$PY" "$B/pipeline/fb_train.py" "$D" --seed "$BANK_A" --output "$stage/fb_net.npz"
    "$PY" "$B/pipeline/fb_train.py" "$D" --seed "$BANK_B" --output "$stage/fb_net_alt.npz"
    "$PY" "$B/pipeline/fit.py" "$stage/members.pt" "$stage/fb_net.npz" "$stage/fb_net_alt.npz" "$D" "$stage"
    mv -- "$stage/members.pt" "$stage/fb_net.npz" "$stage/fb_net_alt.npz" "$stage/fb.npz" "$B/models/"
    for S in $SESSIONS; do
      mkdir -p "$B/models/$S"
      mv -- "$stage/$S/model.npz" "$B/models/$S/"
    done ;;
  generate)
    S="${2:?usage: run_pipeline.sh generate <session>}"
    "$PY" "$B/pipeline/hybrid_gen.py" "$B/models" "$S" "$B/rtl/gen/$S"
    "$PY" "$B/pipeline/update_submission.py" "$B/submission.json" "$S" "$B/rtl/gen/$S/affine.json" ;;
  all)
    "$0" train "${2:?usage: run_pipeline.sh all <data_dir>}"
    for S in $SESSIONS; do "$0" generate "$S"; done ;;
  *)
    echo "usage: $0 train <data_dir> | generate <session> | all <data_dir>"; exit 2 ;;
esac
