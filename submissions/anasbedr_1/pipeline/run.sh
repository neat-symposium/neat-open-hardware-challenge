#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_CORETYPE=Haswell
export PYTHONDONTWRITEBYTECODE=1
exec "${NEAT_PYTHON:-python3}" pipeline/decoder.py "$@"
