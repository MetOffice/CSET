#!/usr/bin/env bash
# Run CSET bake for a recipe file.
set -euo pipefail

recipe_name=$(basename "$1" .yaml)

# Failed recipes are recorded as one directory per recipe and are grouped by
# case date or aggregation for case aggregation recipes)
# Housekeeping keeps data if its directory has any recipes in it, and
# keeps all data if any aggregation recipe failed. The notification
# email lists the failures from the same directories.

if [ -n "${DO_CASE_AGGREGATION-}" ]; then
    failure_group="aggregation"
else
    failure_group="$CYLC_TASK_CYCLE_POINT"
fi
failure_dir="${CYLC_WORKFLOW_SHARE_DIR}/failed_recipes/${failure_group}/${recipe_name}"

# Clear any failure record left by a previous attempt. Only this recipe ever
# writes to its own directory, so this is safe while others run in parallel.
rm -rf -- "$failure_dir"

# Construct command into array.
cset_command=( cset bake \
    --recipe "$1" \
    --output-dir "${CYLC_WORKFLOW_SHARE_DIR}/web/plots/${CYLC_TASK_CYCLE_POINT}/${recipe_name}" \
    ${COLORBAR_FILE:+"--style-file=${CYLC_WORKFLOW_SHARE_DIR}/style.json"} \
    ${PLOT_RESOLUTION:+"--plot-resolution=$PLOT_RESOLUTION"} \
    ${SKIP_WRITE:+"--skip-write"} )

# Print command for easy rerunning.
echo "${cset_command[@]}"

# Bake recipe, recording failure for housekeeping and the notification email.
# On failure, creates failure_dir containing copies of this recipe's
# bunch.<n>.err and bunch.<n>.out logs. When not run under rose bunch (e.g. if debugging by hand or something
# there are no logs to copy, so the empty directory marks the failure.
status=0
"${cset_command[@]}" || status=$?
if (( status != 0 )); then
    echo "Recipe ${recipe_name} failed with exit code ${status}" >&2
    mkdir -p "$failure_dir"
    log_prefix="${ROSE_TASK_LOG_DIR-}/bunch.${ROSE_BUNCH_LOG_PREFIX-}"
    if [[ -n ${ROSE_BUNCH_LOG_PREFIX-} ]]; then
        cp "${log_prefix}.err" "${failure_dir}/${recipe_name}.err" || true
        cp "${log_prefix}.out" "${failure_dir}/${recipe_name}.out" || true
    fi
fi
exit "$status"
