#!/usr/bin/env bash
set -euo pipefail

# Removes intermediatory files to free up disk space. How thoroughly they are
# removed is configurable in rose edit. Raw data is kept for any cycle with
# failed recipes, so they can be rerun.

FAILED_DIR="$CYLC_WORKFLOW_SHARE_DIR/failed_recipes"

# Succeeds if any recipe for the given cycle failed to bake.
cycle_has_failures() {
    compgen -G "$FAILED_DIR/${1}__*" > /dev/null
}

# Remove a cycle's raw data, unless it is needed to rerun failed recipes.
remove_cycle_data() {
    local cycle="$1"
    if cycle_has_failures "$cycle"; then
        echo "Recipes failed for ${cycle}; keeping its cycle data."
        return
    fi
    rm -rfv -- "$CYLC_WORKFLOW_SHARE_DIR/cycle/${cycle}/data"
}

if [[ $HOUSEKEEPING_MODE -lt 0 ]]
then
    >&2 echo 'Invalid HOUSEKEEPING_MODE'
    exit 1
elif [[ $HOUSEKEEPING_MODE -eq 0 ]]
then
    # Housekeeping: None
    echo 'Housekeeping is currently disabled.'
    exit 0
fi

# Keep all data if aggregation recipe fails, as it will need it.
if compgen -G "$FAILED_DIR/aggregation__*" > /dev/null
then
    echo 'Aggregation recipes failed; keeping all raw data.'
    exit 0
fi

if [[ $HOUSEKEEPING_MODE -eq 1 ]]
then
    # Housekeeping: Debug
    echo 'Removing raw data.'
    remove_cycle_data "$CYLC_TASK_CYCLE_POINT"
else
    # Housekeeping: Standard
    echo 'Removing raw data for all cycles.'
    for cycle_dir in "$CYLC_WORKFLOW_SHARE_DIR"/cycle/*/
    do
        [[ -d $cycle_dir ]] || continue  # No cycles at all.
        remove_cycle_data "$(basename "$cycle_dir")"
    done
fi
