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
    {"id": 2, "name": "Cardington"},
    {"id": 1, "name": "Test Model"},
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

    assert recipe.model_ids == [2, 1]
    assert recipe.variables["OBS_NAME"] == "Cardington"
    assert recipe.variables["MODEL_NAME"] == "Test Model"
    assert recipe.aggregation is False


def test_every_recipe_exists_and_has_all_its_variables(monkeypatch):
    """Each yielded recipe is a real file and every $VARIABLE in it is supplied."""
    recipe_dir = Path(CSET.recipes.__file__).parent
    for recipe in _load_recipes(monkeypatch):
        matches = list(recipe_dir.rglob(recipe.recipe))
        if recipe.recipe.startswith("cardington_"):
            continue
        assert len(matches) == 1, recipe.recipe
        needed = set(re.findall(r"\$([A-Z][A-Z0-9_]*)", matches[0].read_text()))
        missing = needed - set(recipe.variables) - {"INPUT_PATHS"}
        assert not missing, f"{recipe.recipe} needs {missing}"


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
            {"id": 1, "name": "Model A"},
            {"id": 3, "name": "Model B"},
        ],
    )

    conf = Config({"CARDINGTON_SINGLE_POINT_TIME_SERIES": True})

    with pytest.raises(
        ValueError,
        match="Cardington model ID",
    ):
        list(cardington.load(conf))


def test_cardington_loader_requires_exactly_one_forecast_model(monkeypatch):
    """Loader rejects configurations without exactly one comparison model."""
    monkeypatch.setattr(
        cardington,
        "get_models",
        lambda _: [
            {"id": 2, "name": "Cardington"},
            {"id": 1, "name": "Model A"},
            {"id": 3, "name": "Model B"},
        ],
    )

    conf = Config({"CARDINGTON_SINGLE_POINT_TIME_SERIES": True})

    with pytest.raises(
        ValueError,
        match="Exactly one forecast model",
    ):
        list(cardington.load(conf))


def test_cardington_model_role_is_selected_by_id(monkeypatch):
    """A forecast name containing Cardington must not change observation role."""
    monkeypatch.setattr(
        cardington,
        "get_models",
        lambda _: [
            {"id": 1, "name": "Cardington control"},
            {"id": 2, "name": "Other observations"},
        ],
    )

    conf = Config(
        {
            "CARDINGTON_SINGLE_POINT_TIME_SERIES": True,
            "CARDINGTON_MODEL_ID": 2,
        }
    )
    recipes = list(cardington.load(conf))

    assert recipes
    assert all(recipe.model_ids == [2, 1] for recipe in recipes)


def test_loader_disabled_yields_no_recipes(monkeypatch):
    """The Cardington loader is inactive when its workflow switch is false."""
    monkeypatch.setattr(cardington, "get_models", lambda _: MODELS)

    conf = Config(
        {
            "CARDINGTON_SINGLE_POINT_TIME_SERIES": False,
        }
    )

    assert list(cardington.load(conf)) == []
