# © Crown copyright, Met Office (2022-2026) and CSET contributors.

"""Tests for the radiosonde recipe loader."""

import pytest

from CSET.loaders import radiosonde
from CSET.recipes import Config

MODELS = [
    {"id": "obs", "name": "Chilbolton Radiosonde"},
    {"id": "model", "name": "Test Model"},
]


def test_radiosonde_loader_yields_recipe(monkeypatch):
    """Yield a tephigram recipe for one sounding and one forecast."""
    monkeypatch.setattr(radiosonde, "get_models", lambda _: MODELS)
    conf = Config({"RADIOSONDE_TEPHIGRAM": True})

    recipes = list(radiosonde.load(conf))

    assert len(recipes) == 1
    assert recipes[0].recipe == "radiosonde_tephigram.yaml"
    assert recipes[0].model_ids == ["obs", "model"]
    assert recipes[0].variables["OBS_NAME"] == "Chilbolton Radiosonde"
    assert recipes[0].variables["MODEL_NAME"] == "Test Model"
    assert recipes[0].variables["TRAJECTORY_FOLLOWING"] is False


def test_radiosonde_loader_trajectory_following(monkeypatch):
    """Pass the trajectory-following option through to the recipe."""
    monkeypatch.setattr(radiosonde, "get_models", lambda _: MODELS)
    conf = Config(
        {
            "RADIOSONDE_TEPHIGRAM": True,
            "RADIOSONDE_TRAJECTORY_FOLLOWING": True,
        }
    )

    recipes = list(radiosonde.load(conf))

    assert len(recipes) == 1
    assert recipes[0].variables["TRAJECTORY_FOLLOWING"] is True


def test_radiosonde_loader_disabled(monkeypatch):
    """Yield no recipes when radiosonde plotting is disabled."""
    monkeypatch.setattr(radiosonde, "get_models", lambda _: MODELS)
    conf = Config({"RADIOSONDE_TEPHIGRAM": False})

    assert list(radiosonde.load(conf)) == []


def test_radiosonde_loader_requires_one_observation(monkeypatch):
    """Require exactly one named radiosonde observation model."""
    monkeypatch.setattr(
        radiosonde,
        "get_models",
        lambda _: [{"id": "model", "name": "Test Model"}],
    )
    conf = Config({"RADIOSONDE_TEPHIGRAM": True})

    with pytest.raises(ValueError, match="Exactly one model.*Radiosonde"):
        list(radiosonde.load(conf))
