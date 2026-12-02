# © Crown copyright, Met Office (2022-2025) and CSET contributors.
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

"""Load radar observation recipes.

Note: the 5km gridded Nimrod product is archived with templated file names using
xkm rather than 5km. Recipes are loaded so that output plots all use
5km for labelling the Nimrod 5km gridded data.
"""

import itertools

from CSET.recipes import Config, RawRecipe, get_models


def select_radar_source(input_source_list: list[str]) -> str:
    """Select the preferred radar source from a list of sources."""
    # Preference list for Nimrod sources, with most preferred heading the list.
    # Note: xkm is 5km gridded Nimrod.
    nimrod_preference = ["Nimrod2km", "Nimrodxkm", "Nimrod1km"]

    preferred_nimrod = ""
    for prefer in reversed(nimrod_preference):
        if any(prefer in source for source in input_source_list):
            preferred_nimrod = prefer
    return preferred_nimrod


def get_radar_sources(conf) -> list[dict]:
    """Load radar observation sources into a single object."""
    # Set initial values for outputs from this function.
    radar_sources = []

    # Append details of required radar observations.
    if conf.NIMROD_COMP_1KM:
        radar_sources.append(
            {
                "name": "Nimrod_1km",
                "id": "Nimrod1km",
                "varname": "Hourly rain accumulation",
            }
        )
        radar_sources.append(
            {
                "name": "Nimrod_1km_weights",
                "id": "Nimrod1km_weights",
                "varname": "Hourly wts accumulation",
            }
        )
    if conf.NIMROD_COMP_2KM:
        radar_sources.append(
            {
                "name": "Nimrod_2km",
                "id": "Nimrod2km",
                "varname": "Hourly rain accumulation",
            }
        )
        radar_sources.append(
            {
                "name": "Nimrod_2km_weights",
                "id": "Nimrod2km_weights",
                "varname": "Hourly wts accumulation",
            }
        )
    if conf.NIMROD_COMP_5KM:
        radar_sources.append(
            {
                "name": "Nimrod_5km",
                "id": "Nimrodxkm",
                "varname": "Hourly rain accumulation",
            }
        )
        radar_sources.append(
            {
                "name": "Nimrod_5km_weights",
                "id": "Nimrodxkm_weights",
                "varname": "Hourly wts accumulation",
            }
        )
    if conf.NIMROD_COMP_5MIN:
        radar_sources.append(
            {
                "name": "Nimrod_5min",
                "id": "Nimrod5min",
                "varname": "Rainfall rate Composite",
            }
        )

    return radar_sources


def _model_and_radar_names_ids(models, accum_radars):
    """Select the model and radar names and ids."""
    # Model names and ids.
    model_names_list = [model["name"] for model in models]
    model_ids_list = [model["id"] for model in models]

    # Nimrod radar source ids.
    radar_source = select_radar_source([source["id"] for source in accum_radars])
    radar_obs_ids = [radar_source]
    radar_wts_ids = [radar_source + "_weights"]

    # Choose the Nimrod radar name.
    radar_name = "Nimrod"
    match radar_source:
        case "Nimrod1km":
            radar_name = "Nimrod_1km"
        case "Nimrod2km":
            radar_name = "Nimrod_2km"
        case "Nimrodxkm":
            radar_name = "Nimrod_5km"

    # Construct the dictionary to return.
    model_and_radar = {
        "radar_source": radar_source,
        "radar_obs_ids": radar_obs_ids,
        "radar_wts_ids": radar_wts_ids,
        "model_names_list": model_names_list,
        "model_ids_list": model_ids_list,
        "combined_names": model_names_list + [radar_name] + [radar_name + "_weights"],
        "radar_name": radar_name,
        "combined_ids": model_ids_list + radar_obs_ids + radar_wts_ids,
    }

    return model_and_radar


def load(conf: Config):
    """Yield recipes from the given workflow configuration."""
    # Load a list of model detail dictionaries.
    models = get_models(conf.asdict())

    # Load the required radar observation sources.
    radar_sources = get_radar_sources(conf)

    # Form the list of accumulated hourly rainfall radar sources.
    accum_radars = [
        radar
        for radar in radar_sources
        if radar["varname"] == "Hourly rain accumulation"
    ]

    # Specify the lateral boundary margin width to use when trimming model fields.
    boundary_margin = 8
    if conf.BOUNDARY_MARGIN:
        boundary_margin = conf.BOUNDARY_MARGIN

    # Surface (2D) fields for Nimrod radar rainfall.
    #
    # These loaders produce 2D plots of both the Nimrod
    # surface rainfall amount in [mm] and the Nimrod weights field, which gives an indication of data quality.
    #
    # The different sources of Nimrod rainfall accumulation have
    # different spatial grids. So each source requires its own
    # recipe to prevent incompatible cubes being created.
    if conf.NIMROD_RADAR_OBS and conf.PROCESS_RADAR_2D and (len(radar_sources) > 0):
        for radar in radar_sources:
            yield RawRecipe(
                recipe="generic_surface_spatial_plot_sequence_radar_rainfall.yaml",
                model_ids=radar["id"],  # -> Becomes $INPUT_PATHS
                variables={
                    "VARNAME": radar["varname"],
                    "RADAR_NAME": radar["name"],
                    "METHOD": "SEQ",
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                aggregation=False,
            )

    # Radar 2D plots using a common domain between model and radar network.
    if conf.NIMROD_RADAR_OBS and conf.PROCESS_RADAR_2D and (len(accum_radars) > 0):
        names_ids = _model_and_radar_names_ids(models, accum_radars)
        yield RawRecipe(
            recipe="model_radar_common_domain_2d_radar.yaml",
            variables={
                "MODEL_VARNAME": "surface_microphysical_rainfall_rate",
                "RADAR_VARNAME": "Hourly rain accumulation",
                "MODEL_NAME": names_ids["model_names_list"][0],
                "RADAR_LABEL": names_ids["radar_name"],
                "RADAR_NAME": names_ids["radar_obs_ids"][0],
                "MASK_NAME": names_ids["radar_wts_ids"][0],
                "METHOD": "SEQ",
                "BOUNDARY_MARGIN": boundary_margin,
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[
                names_ids["model_ids_list"][0],
                names_ids["radar_obs_ids"][0],
                names_ids["radar_wts_ids"][0],
            ],
            aggregation=False,
        )

    # Model rainfall 2D plots using a common domain between model and radar network.
    if conf.NIMROD_RADAR_OBS and conf.PROCESS_RADAR_2D and (len(accum_radars) > 0):
        names_ids = _model_and_radar_names_ids(models, accum_radars)
        # Loop over the model names.
        for idx, model_use in enumerate(names_ids["model_names_list"]):
            yield RawRecipe(
                recipe="model_radar_common_domain_2d_model.yaml",
                variables={
                    "MODEL_VARNAME": "surface_microphysical_rainfall_rate",
                    "RADAR_VARNAME": "Hourly rain accumulation",
                    "MODEL_NAME": model_use,
                    "RADAR_NAME": names_ids["radar_obs_ids"][0],
                    "RADAR_LABEL": names_ids["radar_name"],
                    "MASK_NAME": names_ids["radar_wts_ids"][0],
                    "METHOD": "SEQ",
                    "BOUNDARY_MARGIN": boundary_margin,
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[
                    names_ids["model_ids_list"][idx],
                    names_ids["radar_obs_ids"][0],
                    names_ids["radar_wts_ids"][0],
                ],
                aggregation=False,
            )

    # Histogram sequence rainfall using common domain between
    # model and Nimrod radar observations.
    if (
        conf.NIMROD_RADAR_OBS
        and conf.PROCESS_RADAR_HISTOGRAMS
        and (len(accum_radars) > 0)
    ):
        names_ids = _model_and_radar_names_ids(models, accum_radars)
        for sequence, title in (
            ("time", "sequence plots"),
            ("realization", "case study"),
        ):
            yield RawRecipe(
                recipe="radar_common_domain_histogram.yaml",
                variables={
                    "MODEL_VARNAME": "surface_microphysical_rainfall_rate",
                    "RADAR_VARNAME": "Hourly rain accumulation",
                    "RADAR_WTS_VARNAME": "Hourly wts accumulation",
                    "ALL_LABEL": names_ids["combined_names"],
                    "SEQUENCE": sequence,
                    "OUTPUTS": "all",
                    "BOUNDARY_MARGIN": boundary_margin,
                    "TITLE_STRING": title,
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=names_ids["combined_ids"],
                aggregation=False,
            )

    # Power spectrum sequence rainfall using common domain between
    # model and Nimrod radar observations.
    if (
        conf.NIMROD_RADAR_OBS
        and conf.PROCESS_RADAR_SPECTRUM
        and (len(accum_radars) > 0)
    ):
        names_ids = _model_and_radar_names_ids(models, accum_radars)
        for sequence, title in (("time", "sequence plots"),):
            # Time sequence plots
            yield RawRecipe(
                recipe="radar_common_domain_power_spectrum.yaml",
                variables={
                    "MODEL_VARNAME": "surface_microphysical_rainfall_rate",
                    "RADAR_VARNAME": "Hourly rain accumulation",
                    "RADAR_WTS_VARNAME": "Hourly wts accumulation",
                    "ALL_LABEL": names_ids["combined_names"],
                    "SEQUENCE": sequence,
                    "OUTPUTS": "all",
                    "BOUNDARY_MARGIN": boundary_margin,
                    "TITLE_STRING": title,
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=names_ids["combined_ids"],
                aggregation=False,
            )

        # Mean spectrum over 1 case.
        yield RawRecipe(
            recipe="radar_common_domain_power_spectrum_mean_over_time.yaml",
            variables={
                "MODEL_VARNAME": "surface_microphysical_rainfall_rate",
                "RADAR_VARNAME": "Hourly rain accumulation",
                "RADAR_WTS_VARNAME": "Hourly wts accumulation",
                "ALL_LABEL": names_ids["combined_names"],
                "SEQUENCE": "time",
                "OUTPUTS": "all",
                "BOUNDARY_MARGIN": boundary_margin,
                "TITLE_STRING": "case study",
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=names_ids["combined_ids"],
            aggregation=False,
        )

    # Cell statistics sequence rainfall using common domain between
    # model and Nimrod radar observations.

    FEATURE_TYPES = ["mean", "max", "size", "effective_diameter"]

    if (
        conf.NIMROD_RADAR_OBS
        and conf.PROCESS_RADAR_CELLSTATS
        and (len(accum_radars) > 0)
    ):
        names_ids = _model_and_radar_names_ids(models, accum_radars)
        for sequence, title in (
            ("time", "sequence plots"),
            ("realization", "case study"),
        ):
            field = conf.CELLTRACK_SURFACE_FIELD_NIMROD
            for (ftype,) in itertools.product(FEATURE_TYPES):
                # Finds the feature’s position in FEATURE_TYPES. This position corresponds to the matching entry in CALCULATE_CELLSTATS_OPTIONS
                index = FEATURE_TYPES.index(ftype)
                # Retrieves the configuration flags from the configuration determining which statistics should be calculated
                features = conf.CALCULATE_CELLSTATS_OPTIONS_NIMROD
                # Checks that a flag exists at this position and is enabled. This prevents index errors if the options list is shorter
                if len(features) > index and features[index]:
                    yield RawRecipe(
                        recipe="radar_common_domain_cellstats.yaml",
                        variables={
                            "MODEL_VARNAME": field,
                            "RADAR_VARNAME": "Hourly rain accumulation",
                            "RADAR_WTS_VARNAME": "Hourly wts accumulation",
                            "ALL_LABEL": names_ids["combined_names"],
                            "SEQUENCE": sequence,
                            "FEATURE_TYPE": f"feature_{ftype}",
                            "CELLTRACK_THRESHOLD_NIMROD": conf.CELLTRACK_THRESHOLD_NIMROD,
                            "CELLTRACK_MIN_SIZE_NIMROD": conf.CELLTRACK_MIN_SIZE_NIMROD,
                            "CELLTRACK_UNDER_THRESHOLD_NIMROD": conf.CELLTRACK_UNDER_THRESHOLD_NIMROD,
                            "OUTPUTS": "all",
                            "BOUNDARY_MARGIN": boundary_margin,
                            "TITLE_STRING": title,
                            "SUBAREA_TYPE": conf.SUBAREA_TYPE
                            if conf.SELECT_SUBAREA
                            else None,
                            "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                            if conf.SELECT_SUBAREA
                            else None,
                            "SUBAREA_NAME": conf.SUBAREA_NAME
                            if conf.SELECT_SUBAREA
                            else "",
                        },
                        model_ids=names_ids["combined_ids"],
                        aggregation=False,
                    )
