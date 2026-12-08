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

"""Load Global Precipitation Measurement, GMP,  recipes."""

from CSET.recipes import Config, RawRecipe


def subarea_variables(conf: Config) -> dict:
    """Recipe variables describing the subarea."""
    if conf.PRESET_GPM_DOMAIN:
        return {
            "SUBAREA_NAME": conf.PRESET_GPM_DOMAIN_NAME,
            "SUBAREA_TYPE": "realworld",
            "SUBAREA_EXTENT": None,
        }
    if conf.SELECT_SUBAREA:
        return {
            "SUBAREA_NAME": conf.SUBAREA_NAME,
            "SUBAREA_TYPE": conf.SUBAREA_TYPE,
            "SUBAREA_EXTENT": conf.SUBAREA_EXTENT,
        }
    return {"SUBAREA_NAME": "", "SUBAREA_TYPE": None, "SUBAREA_EXTENT": None}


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
