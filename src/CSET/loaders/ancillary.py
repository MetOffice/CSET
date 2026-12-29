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

"""Load ancillary recipes."""

import itertools
from functools import partial

from CSET.recipes import Config, RawRecipe, get_models


def _make_common_vars_dict(conf: Config):
    return {
        "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
        "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
        "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
    }


# Mark all recipes from this loader as ancillary without repeating the flag.
AncillaryRawRecipe = partial(RawRecipe, ancillary=True, aggregation=False)


def load(conf: Config):
    """Yield recipes from the given workflow configuration."""
    # Load a list of model detail dictionaries.
    models = get_models(conf.asdict())

    COMMON_VARS_DICT = _make_common_vars_dict(conf)

    # Histogram of ancillary fields.
    if conf.HISTOGRAM_ANCILLARY_FIELD:
        for field in conf.ANCILLARY_FIELDS:
            yield AncillaryRawRecipe(
                recipe="generic_surface_histogram_series.yaml",
                variables={
                    "VARNAME": field,
                    "MODEL_NAME": [model["name"] for model in models],
                    "SEQUENCE": "realization",
                    **COMMON_VARS_DICT,
                },
                model_ids=[model["id"] for model in models],
            )

    # Spectrum of ancillary fields.
    if conf.SPECTRUM_ANCILLARY_FIELD:
        for field in conf.ANCILLARY_FIELDS:
            yield AncillaryRawRecipe(
                recipe="generic_surface_power_spectrum_series.yaml",
                variables={
                    "VARNAME": field,
                    "MODEL_NAME": [model["name"] for model in models],
                    "SEQUENCE": "realization",
                    **COMMON_VARS_DICT,
                    "SPECTRUM_SURFACE_FIELD_SEQUENCE": True,
                },
                model_ids=[model["id"] for model in models],
            )

    # Spatial differences of ancillary fields.
    if conf.SPATIAL_DIFFERENCE_ANCILLARY_FIELD:
        base_model = models[0]
        for model, field in itertools.product(models[1:], conf.ANCILLARY_FIELDS):
            yield AncillaryRawRecipe(
                recipe="surface_spatial_difference.yaml",
                variables={
                    "VARNAME": field,
                    "BASE_MODEL": base_model["name"],
                    "OTHER_MODEL": model["name"],
                    "METHOD": "",
                    **COMMON_VARS_DICT,
                },
                model_ids=[base_model["id"], model["id"]],
            )

    # Spatial plots of ancillary fields.
    if conf.SPATIAL_ANCILLARY_FIELD:
        for model, field in itertools.product(models, conf.ANCILLARY_FIELDS):
            yield AncillaryRawRecipe(
                recipe="generic_surface_spatial_plot_sequence.yaml",
                model_ids=model["id"],
                variables={
                    "VARNAME": field,
                    "MODEL_NAME": model["name"],
                    "METHOD": "",
                    **COMMON_VARS_DICT,
                },
            )
