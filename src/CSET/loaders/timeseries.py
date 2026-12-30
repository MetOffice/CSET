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

"""Load timeseries recipes."""

import itertools

from CSET.recipes import Config, RawRecipe, get_models


def load(conf: Config):
    """Yield recipes from the given workflow configuration."""
    # Load a list of model detail dictionaries.
    models = get_models(conf.asdict())

    # Surface timeseries
    if conf.TIMESERIES_SURFACE_FIELD:
        for field in conf.SURFACE_FIELDS:
            yield RawRecipe(
                recipe="generic_surface_domain_mean_time_series.yaml",
                variables={
                    "VARNAME": field,
                    "MODEL_NAME": [model["name"] for model in models],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[model["id"] for model in models],
                aggregation=False,
            )

    # Single point timeseries
    if conf.SURFACE_SINGLE_POINT_TIME_SERIES:
        for field in conf.SURFACE_FIELDS:
            yield RawRecipe(
                recipe="generic_surface_single_point_time_series.yaml",
                variables={
                    "VARNAME": field,
                    "MODEL_NAME": [model["name"] for model in models],
                    "LATITUDE_POINT": conf.LATITUDE_POINT,
                    "LONGITUDE_POINT": conf.LONGITUDE_POINT,
                    "LATLON_IN_TYPE": conf.LATLON_IN_TYPE,
                    "SINGLE_POINT_METHOD": conf.SINGLE_POINT_METHOD,
                },
                model_ids=[model["id"] for model in models],
                aggregation=False,
            )

    # Surface time series: land mask.
    if conf.TIMESERIES_SURFACE_FIELD_SEA_ONLY:
        for field in conf.SURFACE_FIELDS:
            yield RawRecipe(
                recipe="land_mask_for_surface_domain_mean_time_series.yaml",
                variables={
                    "VARNAME": field,
                    "MODEL_NAME": [model["name"] for model in models],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[model["id"] for model in models],
                aggregation=False,
            )

    # Surface time series: sea mask.
    if conf.TIMESERIES_SURFACE_FIELD_LAND_ONLY:
        for field in conf.SURFACE_FIELDS:
            yield RawRecipe(
                recipe="sea_mask_for_surface_domain_mean_time_series.yaml",
                variables={
                    "VARNAME": field,
                    "MODEL_NAME": [model["name"] for model in models],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[model["id"] for model in models],
                aggregation=False,
            )

    # Pressure level fields.
    if conf.TIMESERIES_PLEVEL_FIELD:
        for field, plevel in itertools.product(
            conf.PRESSURE_LEVEL_FIELDS, conf.PRESSURE_LEVELS
        ):
            yield RawRecipe(
                recipe="generic_level_domain_mean_time_series.yaml",
                variables={
                    "VARNAME": field,
                    "LEVELTYPE": "pressure",
                    "LEVEL": plevel,
                    "MODEL_NAME": [model["name"] for model in models],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[model["id"] for model in models],
                aggregation=False,
            )

    # Model level fields
    if conf.TIMESERIES_MLEVEL_FIELD:
        for field, mlevel in itertools.product(
            conf.MODEL_LEVEL_FIELDS, conf.MODEL_LEVELS
        ):
            yield RawRecipe(
                recipe="generic_level_domain_mean_time_series.yaml",
                variables={
                    "VARNAME": field,
                    "LEVELTYPE": "model",
                    "LEVEL": mlevel,
                    "MODEL_NAME": [model["name"] for model in models],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[model["id"] for model in models],
                aggregation=False,
            )

    # Surface Mean Structural Similarity.
    if conf.MEAN_STRUCTURAL_SIMILARITY_SURFACE_FIELD:
        base_model = models[0]
        for model, field in itertools.product(models[1:], conf.SURFACE_FIELDS):
            yield RawRecipe(
                recipe="surface_structural_similarity_mean.yaml",
                variables={
                    "VARNAME": field,
                    "BASE_MODEL": base_model["name"],
                    "OTHER_MODEL": model["name"],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[base_model["id"], model["id"]],
                aggregation=False,
            )

    # Pressure level fields Mean Structural Similarity.
    if conf.MEAN_STRUCTURAL_SIMILARITY_PLEVEL_FIELD:
        base_model = models[0]
        for model, field, plevel in itertools.product(
            models[1:],
            conf.PRESSURE_LEVEL_FIELDS,
            conf.PRESSURE_LEVELS,
        ):
            yield RawRecipe(
                recipe="level_structural_similarity_mean.yaml",
                variables={
                    "VARNAME": field,
                    "LEVELTYPE": "pressure",
                    "LEVEL": plevel,
                    "BASE_MODEL": base_model["name"],
                    "OTHER_MODEL": model["name"],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[base_model["id"], model["id"]],
                aggregation=False,
            )

    # Model level fields Mean Structural Similarity.
    if conf.MEAN_STRUCTURAL_SIMILARITY_MLEVEL:
        base_model = models[0]
        for model, field, mlevel in itertools.product(
            models[1:],
            conf.MODEL_LEVEL_FIELDS,
            conf.MODEL_LEVELS,
        ):
            yield RawRecipe(
                recipe="level_structural_similarity_mean.yaml",
                variables={
                    "VARNAME": field,
                    "LEVELTYPE": "model",
                    "LEVEL": mlevel,
                    "BASE_MODEL": base_model["name"],
                    "OTHER_MODEL": model["name"],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[base_model["id"], model["id"]],
                aggregation=False,
            )

    # Aviation Fog presence
    if conf.AVIATION_FOG_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="aviation_fog_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Fog presence.
    if conf.FOG_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="fog_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Rain presence
    if conf.RAIN_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="rain_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Light rain presence
    if conf.LIGHT_RAIN_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="light_rain_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Moderate rain presence
    if conf.MODERATE_RAIN_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="moderate_rain_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Violent rain presence
    if conf.VIOLENT_RAIN_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="violent_rain_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Heavy rain presence
    if conf.HEAVY_RAIN_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="heavy_rain_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Lightning presence
    if conf.LIGHTNING_PRESENCE_DOMAIN_TIME_SERIES:
        yield RawRecipe(
            recipe="lightning_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Presence of cloud base height lower than 50 m
    if conf.CLOUD_BASE_HEIGHT_LESS_THAN_50_M_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="cloud_base_height_lt_50m_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Air frost presence
    if conf.AIR_FROST_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="air_frost_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Ground frost presence
    if conf.GROUND_FROST_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="ground_frost_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Thick fog presence
    if conf.THICK_FOG_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="thick_fog_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Snow presence
    if conf.SNOW_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="snow_presence_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Surface winds on Beaufort Scale
    if conf.SFC_WIND_BEAUFORT_SCALE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="surface_wind_speed_on_beaufort_scale_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # # Cardington air temperature time series.
    # if conf.CARDINGTON_AIR_TEMPERATURE_SINGLE_POINT_TIME_SERIES:
    #     base_model = models[0]
    #     for model in models[1:]:
    #         yield RawRecipe(
    #             recipe="cardington_air_temperature_single_point_time_series.yaml",
    #             variables={
    #                 "MODEL_NAME": model["name"],
    #             },
    #             model_ids=[base_model["id"], model["id"]],
    #             aggregation=False,
    #         )

    # # Cardington relative humidity time series.
    # if conf.CARDINGTON_RELATIVE_HUMIDITY_SINGLE_POINT_TIME_SERIES:
    #     base_model = models[0]
    #     for model in models[1:]:
    #         yield RawRecipe(
    #             recipe="cardington_relative_humidity_single_point_time_series.yaml",
    #             variables={
    #                 "MODEL_NAME": model["name"],
    #             },
    #             model_ids=[base_model["id"], model["id"]],
    #             aggregation=False,
    #         )
    # Surface wind gusts on Beaufort Scale
    if conf.SFC_WIND_GUSTS_BEAUFORT_SCALE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="surface_wind_gusts_on_beaufort_scale_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Gale force winds presence.
    if conf.SFC_GALE_FORCE_WINDS_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="presence_of_gale_force_winds_at_surface_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Storm force winds presence.
    if conf.SFC_STORM_FORCE_WINDS_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="presence_of_storm_force_winds_at_surface_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Hurricane force winds presence.
    if conf.SFC_HURRICANE_FORCE_WINDS_PRESENCE_DOMAIN_MEAN_TIMESERIES:
        yield RawRecipe(
            recipe="presence_of_hurricane_force_winds_at_surface_domain_mean_time_series.yaml",
            variables={
                "MODEL_NAME": [model["name"] for model in models],
                "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                "SUBAREA_EXTENT": conf.SUBAREA_EXTENT if conf.SELECT_SUBAREA else None,
                "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
            },
            model_ids=[model["id"] for model in models],
            aggregation=False,
        )

    # Create a list of case aggregation types.
    AGGREGATION_TYPES = ["lead_time", "hour_of_day", "validity_time", "all"]

    # Surface (2D) fields.
    for atype, field in itertools.product(AGGREGATION_TYPES, conf.SURFACE_FIELDS):
        index = AGGREGATION_TYPES.index(atype)
        aggregations = conf.TIMESERIES_SURFACE_FIELD_AGGREGATION
        if len(aggregations) > index and aggregations[index]:
            yield RawRecipe(
                recipe=f"generic_surface_domain_mean_time_series_case_aggregation_{atype}.yaml",
                variables={
                    "VARNAME": field,
                    "MODEL_NAME": [model["name"] for model in models],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[model["id"] for model in models],
                aggregation=True,
            )

    # Pressure level fields.
    for atype, field, plevel in itertools.product(
        AGGREGATION_TYPES, conf.PRESSURE_LEVEL_FIELDS, conf.PRESSURE_LEVELS
    ):
        index = AGGREGATION_TYPES.index(atype)
        aggregations = conf.TIMESERIES_PLEVEL_FIELD_AGGREGATION
        if len(aggregations) > index and aggregations[index]:
            yield RawRecipe(
                recipe=f"generic_level_domain_mean_time_series_case_aggregation_{atype}.yaml",
                variables={
                    "VARNAME": field,
                    "LEVELTYPE": "pressure",
                    "LEVEL": plevel,
                    "MODEL_NAME": [model["name"] for model in models],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[model["id"] for model in models],
                aggregation=True,
            )

    # Model level fields.
    for atype, field, mlevel in itertools.product(
        AGGREGATION_TYPES, conf.MODEL_LEVEL_FIELDS, conf.MODEL_LEVELS
    ):
        index = AGGREGATION_TYPES.index(atype)
        aggregations = conf.TIMESERIES_MLEVEL_FIELD_AGGREGATION
        if len(aggregations) > index and aggregations[index]:
            yield RawRecipe(
                recipe=f"generic_level_domain_mean_time_series_case_aggregation_{atype}.yaml",
                variables={
                    "VARNAME": field,
                    "LEVELTYPE": "model",
                    "LEVEL": mlevel,
                    "MODEL_NAME": [model["name"] for model in models],
                    "SUBAREA_TYPE": conf.SUBAREA_TYPE if conf.SELECT_SUBAREA else None,
                    "SUBAREA_EXTENT": conf.SUBAREA_EXTENT
                    if conf.SELECT_SUBAREA
                    else None,
                    "SUBAREA_NAME": conf.SUBAREA_NAME if conf.SELECT_SUBAREA else "",
                },
                model_ids=[model["id"] for model in models],
                aggregation=True,
            )
