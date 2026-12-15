#!/usr/bin/env bash
# Run CSET bake for a recipe file.
set -euo pipefail

recipe_name=$(basename "$1" .yaml)
failed_dir="${CYLC_WORKFLOW_SHARE_DIR}/failed_recipes"

# if case aggregated, then mark the recipe as case aggregated so
# housekeeping knows to keep all case dates data
if [ -n "${DO_CASE_AGGREGATION-}" ]; then
    marker="${failed_dir}/aggregation__${recipe_name}"
else
    marker="${failed_dir}/${CYLC_TASK_CYCLE_POINT}__${recipe_name}"
fi

# Clear any marker left by a previous attempt.
mkdir -p "$failed_dir"
rm -f "$marker"

# Construct command into array.
cset_command=( cset bake \
    --recipe "$1" \
    --output-dir "${CYLC_WORKFLOW_SHARE_DIR}/web/plots/${CYLC_TASK_CYCLE_POINT}/${recipe_name}" \
    ${COLORBAR_FILE:+"--style-file=${CYLC_WORKFLOW_SHARE_DIR}/style.json"} \
    ${PLOT_RESOLUTION:+"--plot-resolution=$PLOT_RESOLUTION"} \
    ${SKIP_WRITE:+"--skip-write"} )

# Print command for easy rerunning.
echo "${cset_command[@]}"

# Bake recipe, recording failure for the notification email.
status=0
"${cset_command[@]}" || status=$?
if (( status != 0 )); then
    echo "Recipe ${recipe_name} failed with exit code ${status}" >&2
    touch "$marker"
fi
exit "$status"
