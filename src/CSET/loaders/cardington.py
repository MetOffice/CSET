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
"""Load Cardington recipes.

Which recipes are generated is defined by CARDINGTON_VARIABLES. Each entry
describes one diagnostic and is expanded to one recipe per height.

Entry keys:

recipe_type
    Selects the recipe template, see CARDINGTON_RECIPES.
plot
    Becomes PLOT_VARNAME.
model
    Model field name. A string becomes VARNAME; a dict gives recipe variable
    names directly. Omitted if the recipe computes the model field itself.
obs
    Observation var_name template. A string becomes OBS_VARNAME; a dict gives
    recipe variable names directly. Templates may use ``{ht}`` for the height
    token (e.g. "10m", "1p2m") and ``{sensor_ht}`` where a sensor is at a
    different height from the diagnostic.
heights
    Heights in metres, giving one recipe each, and becoming OBS_HEIGHT.
    Omitted for variables with no height in their name or recipe.
units
    Becomes UNITS.
extra
    Further fixed recipe variables. Templates may also use ``{obs_name}``.
sensor_heights
    Maps a height to the height used for ``{sensor_ht}``.
"""

from CSET.recipes import Config, RawRecipe, get_models

CARDINGTON_RECIPES = {
    "generic": "cardington_generic_single_point_time_series.yaml",
    "visibility": "cardington_visibility_single_point_time_series.yaml",
    "wind": "cardington_wind_single_point_time_series.yaml",
    "rainfall": "cardington_rainfall_single_point_time_series.yaml",
    "latent": "cardington_latent_heat_single_point_time_series.yaml",
    "sensible": "cardington_sensible_heat_single_point_time_series.yaml",
    "net_rad": "cardington_net_downwelling_radiative_flux_time_series.yaml",
    "total_net_rad": "cardington_total_net_radiative_flux_time_series.yaml",
}

_WIND_HEIGHTS = [2, 10, 25, 50]
_MET_HEIGHTS = [1.2, 10, 25, 50]

CARDINGTON_VARIABLES = [
    {
        "recipe_type": "visibility",
        "plot": "visible range",
        "model": "visibility_in_air",
        "obs": "visibility_belfort_{ht}",
        "heights": [2],
        "units": "km",
        # The CS125 is plotted too if it is in the data.
        "extra": {
            "CS125_VARNAME": "visibility_cs125_{ht}",
            "BELFORT_LABEL": "{obs_name} Belfort",
            "CS125_LABEL": "{obs_name} CS125",
        },
    },
    {
        "recipe_type": "generic",
        "plot": "surface_temperature",
        "model": "grid_surface_temperature",
        "obs": "surface_temperature",
        "heights": [2],
        "units": "°C",
    },
    {
        "recipe_type": "generic",
        "plot": "pressure_barometric",
        "model": "surface_air_pressure",
        "obs": "pressure_barometric",
        "heights": [1.5],
        "units": "hPa",
    },
    {
        "recipe_type": "rainfall",
        "plot": "rainfall rate",
        "model": "surface_microphysical_rainfall_amount",
        "obs": "rain_tipping_bucket_mm",
    },
    {
        "recipe_type": "wind",
        "plot": "wind_speed",
        "obs": "wind_speed_vector_{ht}",
        "heights": _WIND_HEIGHTS,
        "extra": {"U_VARNAME": "x_wind", "V_VARNAME": "y_wind"},
    },
    {
        "recipe_type": "wind",
        "plot": "wind_from_direction",
        "obs": "wind_direction_{ht}",
        "heights": _WIND_HEIGHTS,
        "extra": {"U_VARNAME": "x_wind", "V_VARNAME": "y_wind"},
    },
    {
        "recipe_type": "generic",
        "plot": "air temperature",
        "model": "air_temperature",
        "obs": "air_temperature_rtd_{ht}",
        "heights": _MET_HEIGHTS,
        "units": "°C",
    },
    {
        "recipe_type": "generic",
        "plot": "relative humidity",
        "model": "relative_humidity",
        "obs": "relative_humidity_{ht}",
        "heights": _MET_HEIGHTS,
        "units": "%",
    },
    {
        "recipe_type": "generic",
        "plot": "specific humidity",
        "model": "specific_humidity",
        "obs": "specific_humidity_{ht}",
        "heights": [10],
        "units": "g kg-1",
    },
    {
        "recipe_type": "generic",
        "plot": "dew point",
        "model": "dew_point_temperature_at_screen_level",
        "obs": "dewpoint_temperature_{ht}",
        "heights": _MET_HEIGHTS,
        "units": "°C",
    },
    {
        "recipe_type": "generic",
        "plot": "wind gust",
        "model": "gust_wind_speed_at_10m",
        "obs": "wind_speed_max_{ht}",
        "heights": _WIND_HEIGHTS,
        "units": "m s-1",
    },
    {
        "recipe_type": "latent",
        "plot": "latent heat flux",
        "model": "grid_surface_upward_latent_heat_flux",
        "obs": "wq_covariance_{ht}",
        "heights": [10],
    },
    {
        "recipe_type": "sensible",
        "plot": "sensible heat flux",
        "model": "grid_surface_upward_sensible_heat_flux",
        "obs": {
            "WT_VARNAME": "wt_covariance_{ht}",
            "AIR_TEMP_VARNAME": "air_temperature_rtd_{sensor_ht}",
            "PRESSURE_VARNAME": "pressure_barometric",
        },
        "heights": _WIND_HEIGHTS,
        # There is no 2 m temperature sensor; the 1.2 m one is used instead.
        "sensor_heights": {2: 1.2},
    },
    {
        "recipe_type": "generic",
        "plot": "downwelling shortwave",
        "model": "surface_downwelling_shortwave_flux_in_air",
        "obs": "swrad_downwelling",
        "heights": [4],
        "units": "W m-2",
    },
    {
        "recipe_type": "generic",
        "plot": "downwelling longwave",
        "model": "surface_downwelling_longwave_flux_in_air",
        "obs": "lwrad_downwelling",
        "heights": [4],
        "units": "W m-2",
    },
    {
        "recipe_type": "net_rad",
        "plot": "shortwave",
        "model": "surface_net_downward_shortwave_flux",
        "obs": {"OBS_DN": "swrad_downwelling", "OBS_UP": "swrad_upwelling"},
        "extra": {"OBS_HEIGHT": "4"},
    },
    {
        "recipe_type": "net_rad",
        "plot": "longwave",
        "model": "surface_net_downward_longwave_flux",
        "obs": {"OBS_DN": "lwrad_downwelling", "OBS_UP": "lwrad_upwelling"},
        "extra": {"OBS_HEIGHT": "4"},
    },
    {
        "recipe_type": "total_net_rad",
        "plot": "net_radiative_flux",
        "model": {
            "MODEL_SW": "surface_net_downward_shortwave_flux",
            "MODEL_LW": "surface_net_downward_longwave_flux",
        },
        "obs": {
            "OBS_SW_DN": "swrad_downwelling",
            "OBS_SW_UP": "swrad_upwelling",
            "OBS_LW_DN": "lwrad_downwelling",
            "OBS_LW_UP": "lwrad_upwelling",
        },
        "extra": {"OBS_HEIGHT": "4"},
    },
]


def height_token(ht: float) -> str:
    """Convert height to the token used in Cardington variable names."""
    # Cardington uses "1p2m" for 1.2 m.
    if abs(ht - 1.2) < 1e-9:
        return "1p2m"

    # Integers become "2m", "10m", etc.
    if float(ht).is_integer():
        return f"{int(ht)}m"

    # Fallback for other non-integer heights, e.g. 0.5 -> "0p5m".
    return f"{str(ht).replace('.', 'p')}m"


def expand_entry(entry: dict, obs_name: str):
    """Yield the (recipe, variables) pairs for one table entry, one per height."""
    for height in entry.get("heights", [None]):
        fields = {"obs_name": obs_name}
        if height is not None:
            sensor_height = entry.get("sensor_heights", {}).get(height, height)
            fields["ht"] = height_token(height)
            fields["sensor_ht"] = height_token(sensor_height)

        variables = {}
        for key, value in (
            ("OBS_VARNAME", entry["obs"]),
            ("VARNAME", entry.get("model")),
        ):
            if isinstance(value, dict):
                variables.update({k: v.format(**fields) for k, v in value.items()})
            elif value is not None:
                variables[key] = value.format(**fields)
        variables["PLOT_VARNAME"] = entry["plot"]
        if height is not None:
            variables["OBS_HEIGHT"] = height
        if "units" in entry:
            variables["UNITS"] = entry["units"]
        variables.update(
            {k: v.format(**fields) for k, v in entry.get("extra", {}).items()}
        )
        yield CARDINGTON_RECIPES[entry["recipe_type"]], variables


def load(conf: Config):
    """Yield recipes from the given workflow configuration."""
    Models = get_models(conf.asdict())

    if conf.CARDINGTON_SINGLE_POINT_TIME_SERIES:
        cardington_model_id = int(conf.CARDINGTON_MODEL_ID or 2)
        cardington_model = next(
            (model for model in Models if model["id"] == cardington_model_id),
            None,
        )
        if cardington_model is None:
            raise ValueError(
                f"Cardington model ID {cardington_model_id} must identify "
                "a configured model."
            )
        models_ = [model for model in Models if model["id"] != cardington_model_id]
        if len(models_) == 0:
            raise ValueError(
                "Exactly one forecast model must be configured for the "
                "Cardington diagnostics; found 0."
            )
        if len(models_) != 1:
            raise ValueError(
                "Exactly one forecast model must be configured for the "
                "Cardington diagnostics; "
                f"found {len(models_)}."
            )
        model = models_[0]

        for entry in CARDINGTON_VARIABLES:
            for recipe, variables in expand_entry(entry, cardington_model["name"]):
                yield RawRecipe(
                    recipe=recipe,
                    variables={
                        "MODEL_NAME": model["name"],
                        "OBS_NAME": cardington_model["name"],
                        **variables,
                    },
                    model_ids=[cardington_model["id"], model["id"]],
                    aggregation=False,
                )
