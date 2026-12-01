# © Crown copyright, Met Office (2022-2026) and CSET contributors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Load cellstats recipes."""

import itertools

from CSET.recipes import Config, RawRecipe, get_models


def load(conf: Config):
    """Yield recipes from the given workflow configuration."""
    # Load a list of model detail dictionaries.
    models = get_models(conf.asdict())
    # Define the types of features to calculate for cell statistics such as size of cell, mean of cell value
    #    FEATURE_TYPES = [
    #        "feature_mean",
    #        "feature_max",
    #        "feature_size",
    #        "feature_effective_diameter",
    #    ]
    FEATURE_TYPES = [
        "mean",
        "max",
        "size",
        "effective_diameter",
    ]
    # Runs the recipe generation only when cell tracking is enabled in rose configuration.
    if conf.RUN_CELL_TRACKING:
        # Reads the surface field from the configuration, such as the field used to identify tracked cells.
        field = conf.CELLTRACK_SURFACE_FIELD
        # Iterates over FEATURE_TYPES. itertools.product(FEATURE_TYPES) is used because the feature names are unpacked as (ftype,)
        for (ftype,) in itertools.product(FEATURE_TYPES):
            # Finds the feature’s position in FEATURE_TYPES. This position corresponds to the matching entry in CALCULATE_CELLSTATS_OPTIONS
            index = FEATURE_TYPES.index(ftype)
            # Retrieves the configuration flags from the configuration determining which statistics should be calculated
            features = conf.CALCULATE_CELLSTATS_OPTIONS
            # Checks that a flag exists at this position and is enabled. This prevents index errors if the options list is shorter
            if len(features) > index and features[index]:
                yield RawRecipe(
                    recipe="generic_surface_cell_stats.yaml",
                    variables={
                        "VARNAME": field,
                        "FEATURE_TYPE": f"feature_{ftype}",
                        "MODEL_NAME": [model["name"] for model in models],
                        "CELLTRACK_THRESHOLD": conf.CELLTRACK_THRESHOLD,
                        "CELLTRACK_MIN_SIZE": conf.CELLTRACK_MIN_SIZE,
                        "CELLTRACK_UNDER_THRESHOLD": conf.CELLTRACK_UNDER_THRESHOLD,
                    },
                    model_ids=[model["id"] for model in models],
                    aggregation=False,
                )
