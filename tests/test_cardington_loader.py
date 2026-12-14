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
"""Tests for the Cardington recipe loader."""

import re
from pathlib import Path

import pytest

import CSET.recipes
from CSET.loaders import cardington
from CSET.recipes import Config

MODELS = [
    {"id": "obs", "name": "Cardington"},
    {"id": "model", "name": "Test Model"},
]


def _load_recipes(monkeypatch, **config):
    """Load Cardington recipes using a minimal two-model configuration."""
    monkeypatch.setattr(cardington, "get_models", lambda _: MODELS)

    variables = {
        "CARDINGTON_SINGLE_POINT_TIME_SERIES": True,
        **config,
    }

    return list(cardington.load(Config(variables)))


def _find_recipe(recipes, recipe_name, **variables):
    """Return the unique recipe matching its name and selected variables."""
    matches = [
        recipe
        for recipe in recipes
        if recipe.recipe == recipe_name
        and all(recipe.variables.get(key) == value for key, value in variables.items())
    ]

    assert len(matches) == 1, (
        f"Expected one {recipe_name!r} recipe matching {variables!r}; "
        f"found {len(matches)}."
    )

    return matches[0]


@pytest.mark.parametrize(
    ("height", "expected"),
    [
        (1.2, "1p2m"),
        (2, "2m"),
        (10, "10m"),
        (0.5, "0p5m"),
    ],
)
def test_height_token(height, expected):
    """Cardington heights are converted to the variable-name token format."""
    assert cardington.height_token(height) == expected


def test_loader_sets_model_names_and_ids(monkeypatch):
    """Recipes use Cardington first and the forecast model second."""
    recipes = _load_recipes(monkeypatch)
    recipe = recipes[0]

    assert recipe.model_ids == ["obs", "model"]
    assert recipe.variables["OBS_NAME"] == "Cardington"
    assert recipe.variables["MODEL_NAME"] == "Test Model"
    assert recipe.aggregation is False


def test_every_recipe_exists_and_has_all_its_variables(monkeypatch):
    """Each yielded recipe is a real file and every $VARIABLE in it is supplied."""
    recipe_dir = Path(CSET.recipes.__file__).parent
    for recipe in _load_recipes(monkeypatch):
        matches = list(recipe_dir.rglob(recipe.recipe))
        assert len(matches) == 1, recipe.recipe
        needed = set(re.findall(r"\$([A-Z][A-Z0-9_]*)", matches[0].read_text()))
        missing = needed - set(recipe.variables) - {"INPUT_PATHS"}
        assert not missing, f"{recipe.recipe} needs {missing}"
        # Template substitution is by prefix, so one name must not start another.
        clashes = {a for a in needed for b in needed if a != b and b.startswith(a)}
        assert not clashes, f"{recipe.recipe} has prefix-clashing {clashes}"


def test_loader_expands_heights_into_variable_names(monkeypatch):
    """Heights fill the obs var_name template, with the 2 m sensible-heat exception."""
    recipes = _load_recipes(monkeypatch)

    temperature = _find_recipe(
        recipes,
        "cardington_generic_single_point_time_series.yaml",
        OBS_VARNAME="air_temperature_rtd_1p2m",
    )
    assert temperature.variables["OBS_HEIGHT"] == 1.2
    assert temperature.variables["UNITS"] == "°C"

    sensible = _find_recipe(
        recipes,
        "cardington_sensible_heat_single_point_time_series.yaml",
        OBS_HEIGHT=2,
    )
    assert sensible.variables["WT_VARNAME"] == "wt_covariance_2m"
    assert sensible.variables["AIR_TEMP_VARNAME"] == "air_temperature_rtd_1p2m"


def test_humidity_and_downwelling_flux_diagnostics_are_generated(monkeypatch):
    """Specific humidity and non-net downwelling fluxes use the generic recipe."""
    recipes = _load_recipes(monkeypatch)
    generic = "cardington_generic_single_point_time_series.yaml"

    humidity = _find_recipe(recipes, generic, OBS_VARNAME="specific_humidity_10m")
    assert humidity.variables["VARNAME"] == "specific_humidity"
    assert humidity.variables["UNITS"] == "g kg-1"

    for obs, model in [
        ("swrad_downwelling", "surface_downwelling_shortwave_flux_in_air"),
        ("lwrad_downwelling", "surface_downwelling_longwave_flux_in_air"),
    ]:
        flux = _find_recipe(recipes, generic, OBS_VARNAME=obs)
        assert flux.variables["VARNAME"] == model
        assert flux.variables["UNITS"] == "W m-2"


def test_soil_temperature_sensors_map_to_model_layers(monkeypatch):
    """Each soil sensor pairs with its model layer, boundary depths going upward."""
    recipes = _load_recipes(monkeypatch)
    soil = "cardington_soil_temperature_single_point_time_series.yaml"
    layers = {
        "temperature_soil_1cm_south": 1,
        "temperature_soil_10cm_south": 1,
        "temperature_soil_17cm_south": 2,
        "temperature_soil_35cm_south": 2,
        "temperature_soil_65cm_south": 3,
        "temperature_soil_1m_south": 3,
    }
    for obs, layer in layers.items():
        recipe = _find_recipe(recipes, soil, OBS_VARNAME=obs)
        assert recipe.variables["LAYER_NUMBER"] == layer
        assert recipe.variables["UNITS"] == "°C"
    top = _find_recipe(recipes, soil, OBS_VARNAME="temperature_soil_1cm_south")
    assert top.variables["LAYER_DEPTH"] == 0.05


def test_soil_backup_sensors_and_moisture_layers(monkeypatch):
    """Backups sit in the same layer; sensors without one use themselves."""
    recipes = _load_recipes(monkeypatch)
    temperature = "cardington_soil_temperature_single_point_time_series.yaml"
    moisture = "cardington_soil_moisture_single_point_time_series.yaml"
    backups = {
        (temperature, "temperature_soil_17cm_south"): "temperature_soil_22cm_south_B",
        (temperature, "temperature_soil_1cm_south"): "temperature_soil_1cm_south",
        (moisture, "moisture_soil_22cm_south"): "moisture_soil_20cm_south_B",
        (moisture, "moisture_soil_1p6m_south"): "moisture_soil_1m_south_B",
        (moisture, "moisture_soil_2cm_south"): "moisture_soil_2cm_south",
    }
    for (name, obs), backup in backups.items():
        recipe = _find_recipe(recipes, name, OBS_VARNAME=obs)
        assert recipe.variables["BACKUP_VARNAME"] == backup
    for obs, layer in {
        "moisture_soil_2cm_south": 1,
        "moisture_soil_10cm_south": 1,
        "moisture_soil_22cm_south": 2,
        "moisture_soil_57cm_south": 3,
        "moisture_soil_1p6m_south": 4,
    }.items():
        recipe = _find_recipe(recipes, moisture, OBS_VARNAME=obs)
        assert recipe.variables["LAYER_NUMBER"] == layer
        assert recipe.variables["VARNAME"] == "moisture_content_of_soil_layer"
    for recipe in (r for r in recipes if r.recipe == temperature):
        backup = recipe.variables["BACKUP_DEPTH"]
        assert cardington.soil_layer(backup) == recipe.variables["LAYER_NUMBER"]


def test_visibility_labels_use_observation_name(monkeypatch):
    """The Belfort and CS125 lines are labelled from the Cardington input name."""
    recipe = _find_recipe(
        _load_recipes(monkeypatch),
        "cardington_visibility_single_point_time_series.yaml",
    )
    assert recipe.variables["BELFORT_LABEL"] == "Cardington Belfort"
    assert recipe.variables["CS125_LABEL"] == "Cardington CS125"
    assert recipe.variables["CS125_VARNAME"] == "visibility_cs125_2m"


def test_cardington_loader_requires_exactly_one_cardington_model(monkeypatch):
    """Loader rejects configurations without exactly one Cardington input."""
    monkeypatch.setattr(
        cardington,
        "get_models",
        lambda _: [
            {"id": "model_a", "name": "Model A"},
            {"id": "model_b", "name": "Model B"},
        ],
    )

    conf = Config({"CARDINGTON_SINGLE_POINT_TIME_SERIES": True})

    with pytest.raises(
        ValueError,
        match="Exactly one Cardington input",
    ):
        list(cardington.load(conf))


def test_cardington_loader_requires_exactly_one_forecast_model(monkeypatch):
    """Loader rejects configurations without exactly one comparison model."""
    monkeypatch.setattr(
        cardington,
        "get_models",
        lambda _: [
            {"id": "obs", "name": "Cardington"},
            {"id": "model_a", "name": "Model A"},
            {"id": "model_b", "name": "Model B"},
        ],
    )

    conf = Config({"CARDINGTON_SINGLE_POINT_TIME_SERIES": True})

    with pytest.raises(
        ValueError,
        match="Exactly one forecast model",
    ):
        list(cardington.load(conf))


def test_loader_disabled_yields_no_recipes(monkeypatch):
    """The Cardington loader is inactive when its workflow switch is false."""
    monkeypatch.setattr(cardington, "get_models", lambda _: MODELS)

    conf = Config(
        {
            "CARDINGTON_SINGLE_POINT_TIME_SERIES": False,
        }
    )

    assert list(cardington.load(conf)) == []
