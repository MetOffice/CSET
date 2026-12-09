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

"""Load Global Precipitation Measurement, GPM,  recipes."""

import logging

from CSET.recipes import Config, RawRecipe

logger = logging.getLogger(__name__)
NO_SUBAREA = {
    "SUBAREA_NAME": "FALL BACK DOMAIN",
    "SUBAREA_TYPE": None,
    "SUBAREA_EXTENT": None,
}


def subarea_variables(conf: Config) -> dict:
    """Recipe variables describing the subarea."""
    if conf.PRESET_GPM_DOMAIN:
        return {
            "SUBAREA_NAME": conf.PRESET_GPM_DOMAIN_NAME,
            "SUBAREA_TYPE": "realworld",
            "SUBAREA_EXTENT": None,
        }
    if conf.SELECT_SUBAREA:
        if conf.SUBAREA_TYPE != "realworld":
            logger.warning(
                "SUBAREA_TYPE '%s' is relative to the model grid and cannot be "
                "applied to GPM observations; plotting the full GPM domain. "
                "Use a 'realworld' subarea or PRESET_GPM_DOMAIN to cut GPM.",
                conf.SUBAREA_TYPE,
            )
            return NO_SUBAREA
        return {
            "SUBAREA_NAME": conf.SUBAREA_NAME,
            "SUBAREA_TYPE": conf.SUBAREA_TYPE,
            "SUBAREA_EXTENT": conf.SUBAREA_EXTENT,
        }
    return NO_SUBAREA


def load(conf: Config):
    """Yield recipes from the given workflow configuration."""
    # Surface (2D) fields for GPM rainfall.

    subarea_vars = subarea_variables(conf)
    if conf.GPM_OBS:
        yield RawRecipe(
            recipe="generic_surface_spatial_plot_sequence_gpm_rainfall.yaml",
            model_ids=["GPM"],
            variables={
                "VARNAME": "precipitation_flux",
                "METHOD": "SEQ",
                **subarea_vars,
            },
            aggregation=False,
        )
