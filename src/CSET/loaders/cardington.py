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
describes one diagnostic and is expanded to one recipe per height (or per
soil depth).

Entry keys:

kind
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
depths
    Soil sensor depths in metres, giving one recipe each. ``{ht}`` is the depth
    token (e.g. "10cm", "1m"). Each sensor is compared with the model soil
    layer containing it, a sensor on a layer boundary belonging to the upper
    layer. Becomes OBS_DEPTH, LAYER_NUMBER and LAYER_DEPTH.
backup_obs, backups
    A backup sensor used to fill gaps in a soil sensor. ``backup_obs`` is the
    var_name template, with ``{ht}`` the backup depth token, and ``backups``
    maps a sensor depth to the backup sensor depth, which may differ. Become
    BACKUP_VARNAME and BACKUP_DEPTH, which equal OBS_VARNAME and OBS_DEPTH when
    a sensor has no backup.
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
    "soil_temperature": "cardington_soil_temperature_single_point_time_series.yaml",
    "soil_moisture": "cardington_soil_moisture_single_point_time_series.yaml",
}

# Model soil layers as (bottom, centre) depths in metres, top layer first.
_SOIL_LAYERS = [(0.1, 0.05), (0.35, 0.225), (1.0, 0.675), (3.0, 2.0)]
_SOIL_DEPTHS = [0.01, 0.04, 0.07, 0.1, 0.17, 0.35, 0.65, 1.0]
_SOIL_MOISTURE_DEPTHS = [0.02, 0.1, 0.22, 0.57, 1.6]
# Backup sensors, as {sensor depth: backup depth}: ML3 theta probe temperatures
# and PR2 profile probe moistures.
_SOIL_TEMPERATURE_BACKUPS = {0.1: 0.1, 0.17: 0.22, 0.35: 0.22, 0.65: 0.57}
_SOIL_MOISTURE_BACKUPS = {0.1: 0.1, 0.22: 0.2, 0.57: 0.6, 1.6: 1.0}

_WIND_HEIGHTS = [2, 10, 25, 50]
_MET_HEIGHTS = [1.2, 10, 25, 50]

CARDINGTON_VARIABLES = [
    {
        "kind": "visibility",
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
        "kind": "generic",
        "plot": "surface_temperature",
        "model": "grid_surface_temperature",
        "obs": "surface_temperature",
        "heights": [2],
        "units": "°C",
    },
    {
        "kind": "generic",
        "plot": "pressure_barometric",
        "model": "surface_air_pressure",
        "obs": "pressure_barometric",
        "heights": [1.5],
        "units": "hPa",
    },
    {
        "kind": "rainfall",
        "plot": "rainfall rate",
        "model": "surface_microphysical_rainfall_amount",
        "obs": "rain_tipping_bucket_mm",
    },
    {
        "kind": "wind",
        "plot": "wind_speed",
        "obs": "wind_speed_vector_{ht}",
        "heights": _WIND_HEIGHTS,
        "extra": {"U_VARNAME": "x_wind", "V_VARNAME": "y_wind"},
    },
    {
        "kind": "wind",
        "plot": "wind_from_direction",
        "obs": "wind_direction_{ht}",
        "heights": _WIND_HEIGHTS,
        "extra": {"U_VARNAME": "x_wind", "V_VARNAME": "y_wind"},
    },
    {
        "kind": "generic",
        "plot": "air temperature",
        "model": "air_temperature",
        "obs": "air_temperature_rtd_{ht}",
        "heights": _MET_HEIGHTS,
        "units": "°C",
    },
    {
        "kind": "generic",
        "plot": "relative humidity",
        "model": "relative_humidity",
        "obs": "relative_humidity_{ht}",
        "heights": _MET_HEIGHTS,
        "units": "%",
    },
    {
        "kind": "generic",
        "plot": "specific humidity",
        "model": "specific_humidity",
        "obs": "specific_humidity_{ht}",
        "heights": [10],
        "units": "g kg-1",
    },
    {
        "kind": "generic",
        "plot": "dew point",
        "model": "dew_point_temperature_at_screen_level",
        "obs": "dewpoint_temperature_{ht}",
        "heights": _MET_HEIGHTS,
        "units": "°C",
    },
    {
        "kind": "generic",
        "plot": "wind gust",
        "model": "gust_wind_speed_at_10m",
        "obs": "wind_speed_max_{ht}",
        "heights": _WIND_HEIGHTS,
        "units": "m s-1",
    },
    {
        "kind": "latent",
        "plot": "latent heat flux",
        "model": "grid_surface_upward_latent_heat_flux",
        "obs": "wq_covariance_{ht}",
        "heights": [10],
    },
    {
        "kind": "sensible",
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
        "kind": "generic",
        "plot": "downwelling shortwave",
        "model": "surface_downwelling_shortwave_flux_in_air",
        "obs": "swrad_downwelling",
        "heights": [4],
        "units": "W m-2",
    },
    {
        "kind": "generic",
        "plot": "downwelling longwave",
        "model": "surface_downwelling_longwave_flux_in_air",
        "obs": "lwrad_downwelling",
        "heights": [4],
        "units": "W m-2",
    },
    {
        "kind": "net_rad",
        "plot": "shortwave",
        "model": "surface_net_downward_shortwave_flux",
        "obs": {"OBS_DN": "swrad_downwelling", "OBS_UP": "swrad_upwelling"},
        "extra": {"OBS_HEIGHT": "4"},
    },
    {
        "kind": "net_rad",
        "plot": "longwave",
        "model": "surface_net_downward_longwave_flux",
        "obs": {"OBS_DN": "lwrad_downwelling", "OBS_UP": "lwrad_upwelling"},
        "extra": {"OBS_HEIGHT": "4"},
    },
    {
        "kind": "soil_temperature",
        "plot": "soil temperature",
        "model": "soil_temperature",
        "obs": "temperature_soil_{ht}_south",
        "depths": _SOIL_DEPTHS,
        "backup_obs": "temperature_soil_{ht}_south_B",
        "backups": _SOIL_TEMPERATURE_BACKUPS,
        "units": "°C",
    },
    {
        "kind": "soil_moisture",
        "plot": "soil moisture",
        "model": "moisture_content_of_soil_layer",
        "obs": "moisture_soil_{ht}_south",
        "depths": _SOIL_MOISTURE_DEPTHS,
        "backup_obs": "moisture_soil_{ht}_south_B",
        "backups": _SOIL_MOISTURE_BACKUPS,
    },
    {
        "kind": "total_net_rad",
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


def depth_token(depth: float) -> str:
    """Convert a soil depth in metres to the token used in variable names."""
    # Cardington uses "10cm" below a metre and "1m" at it.
    if depth >= 1:
        return f"{depth:g}m".replace(".", "p")
    return f"{round(depth * 100)}cm"


def soil_layer(depth: float) -> int:
    """Return the 1-based model soil layer containing a depth in metres."""
    for number, (bottom, _) in enumerate(_SOIL_LAYERS, start=1):
        if depth <= bottom + 1e-9:
            return number
    raise ValueError(f"Depth {depth} m is below the deepest model soil layer.")


def expand_entry(entry: dict, obs_name: str):
    """Yield the (recipe, variables) pairs for one table entry.

    There is one recipe per height, or per soil depth.
    """
    for height in entry.get("heights", [None]):
        for depth in entry.get("depths", [None]):
            fields = {"obs_name": obs_name}
            extra_variables = {}
            if height is not None:
                sensor_height = entry.get("sensor_heights", {}).get(height, height)
                fields["ht"] = height_token(height)
                fields["sensor_ht"] = height_token(sensor_height)
                extra_variables["OBS_HEIGHT"] = height
            if depth is not None:
                layer = soil_layer(depth)
                fields["ht"] = depth_token(depth)
                extra_variables["OBS_DEPTH"] = depth
                extra_variables["LAYER_NUMBER"] = layer
                extra_variables["LAYER_DEPTH"] = _SOIL_LAYERS[layer - 1][1]
                backup_depth = entry.get("backups", {}).get(depth)
                if backup_depth is None:
                    backup = entry["obs"].format(**fields)
                    backup_depth = depth
                else:
                    backup = entry["backup_obs"].format(
                        **{**fields, "ht": depth_token(backup_depth)}
                    )
                extra_variables["BACKUP_VARNAME"] = backup
                extra_variables["BACKUP_DEPTH"] = backup_depth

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
            variables.update(extra_variables)
            if "units" in entry:
                variables["UNITS"] = entry["units"]
            variables.update(
                {k: v.format(**fields) for k, v in entry.get("extra", {}).items()}
            )
            yield CARDINGTON_RECIPES[entry["kind"]], variables


def load(conf: Config):
    """Yield recipes from the given workflow configuration."""
    models = get_models(conf.asdict())

    if conf.CARDINGTON_SINGLE_POINT_TIME_SERIES:
        cardington_models = [model for model in models if "Cardington" in model["name"]]
        non_cardington_models = [
            model for model in models if "Cardington" not in model["name"]
        ]
        if len(cardington_models) != 1:
            raise ValueError(
                "Exactly one Cardington input must be configured; "
                f"found {len(cardington_models)}."
            )
        if len(non_cardington_models) != 1:
            raise ValueError(
                "Exactly one forecast model must be configured for the "
                "Cardington diagnostics; "
                f"found {len(non_cardington_models)}."
            )

        cardington_model = cardington_models[0]
        model = non_cardington_models[0]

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
