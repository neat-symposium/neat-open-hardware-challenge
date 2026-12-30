#!/usr/bin/env bash
# Continue from native model outputs created by run_pipeline.sh in this run.
set -euo pipefail

pipeline="$(cd "$(dirname "$0")" && pwd)"
python="${NEAT_PYTHON:-python3}"
data="${1:?masked recording directory required}"
model="${2:?training output directory required}"
correction="$pipeline/corrections"
forests="$pipeline/forests"
emit="$pipeline/emit"
upstream="$model/upstream"
core="$model/core"
e5="$model/memory/multihorizon.npz"

"$python" "$correction/prepare_inputs.py" adapter --core "$core" \
  --core-code "$pipeline/core" --upstream-code "$upstream/pipeline" --out "$model/adapter"
"$python" "$correction/motion_stage.py" --masked-data "$data" --core "$core" \
  --upstream-models "$upstream/models" --out "$model/motion"
"$python" "$correction/teacher_assembly.py" prepare --masked-data "$data" \
  --adapter "$model/adapter" --out "$model/teacher-cache"
for kind in first direct; do
  "$python" "$correction/teacher_assembly.py" train --cache "$model/teacher-cache" \
    --kind "$kind" --out "$model/teachers"
done

teacher_options=(--masked-data "$data" --cache "$model/teacher-cache" --checkpoints "$model/teachers"
                 --adapter "$model/adapter" --motion "$model/motion")
"$python" "$correction/teacher_assembly.py" assemble "${teacher_options[@]}" --out "$model/teacher-predictions"
"$python" "$forests/prepare_features.py" --recordings "$data" --core "$core" \
  --teachers "$model/teacher-predictions" --out "$model/forest-features"
"$python" "$forests/fit_forest.py" --features "$model/forest-features" --deploy-trees 32 --out "$model/forest"
"$python" "$forests/forest_teachers.py" --core "$core" --features "$model/forest-features" \
  --forest "$model/forest" --upstream-code "$upstream/pipeline" --out "$model/forest-teachers"
"$python" "$correction/teacher_assembly.py" assemble "${teacher_options[@]}" \
  --teacher-forests "$model/forest-teachers" --out "$model/teacher-final"
"$python" "$correction/prepare_inputs.py" corrections --core "$core" --features "$model/forest-features" \
  --forest "$model/forest" --teacher "$model/teacher-final" --forest-code "$forests" --out "$model/correction-cache"
"$python" "$correction/correction_fit.py" --masked-data "$data" --cache "$model/correction-cache" \
  --out "$model/correction-fit" --portable
"$python" "$emit/fresh_headers.py" --upstream "$upstream/rtl/gen" --e5 "$e5" \
  --native-models "$upstream/models" \
  --forest "$model/forest" --corrections "$model/correction-fit" \
  --observer-template "$emit/observer_template.sv.in" --out "$model/headers"
"$python" "$emit/compose.py" --upstream "$upstream/rtl/gen" --fits "$core" --e5 "$e5" \
  --forest-params "$model/forest-features" --forest-model "$model/forest/model" \
  --corrections "$model/correction-fit/correction-images.json" --out "$model/images"
