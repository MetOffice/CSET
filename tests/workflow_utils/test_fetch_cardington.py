# © Crown copyright, Met Office (2022-2026) and CSET contributors.

"""Tests for the dedicated Cardington fetch workflow app."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT_PATH = (
    Path(__file__).parents[2]
    / "src"
    / "CSET"
    / "cset_workflow"
    / "app"
    / "fetch_cardington"
    / "bin"
    / "fetch_cardington.py"
)
SPEC = importlib.util.spec_from_file_location("fetch_cardington", SCRIPT_PATH)
fetch_cardington = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fetch_cardington)


def test_load_path_template(tmp_path):
    """Load the Cardington archive template from restricted configuration."""
    config = tmp_path / "restricted_cardington_met_office.json"
    config.write_text(
        json.dumps(
            {
                "archive_path_template": (
                    "/restricted/cardington/{interval}/cardington_%Y%m%d_{interval}.nc"
                )
            }
        )
    )

    assert (
        fetch_cardington._load_path_template(config)
        == "/restricted/cardington/{interval}/cardington_%Y%m%d_{interval}.nc"
    )


def test_load_path_template_requires_restricted_key(tmp_path):
    """Reject restricted configuration with no archive path template."""
    config = tmp_path / "restricted_cardington_met_office.json"
    config.write_text(json.dumps({}))

    with pytest.raises(KeyError, match="archive_path_template"):
        fetch_cardington._load_path_template(config)


def test_template_cardington_paths():
    """Fill interval and cycle date placeholders."""
    template = (
        "/restricted/cardington/{interval}/metoffice-cardington_%Y%m%d_{interval}_v1.nc"
    )

    assert fetch_cardington._template_cardington_paths(
        template,
        "20230620T1200Z",
        "30min",
    ) == ["/restricted/cardington/30min/metoffice-cardington_20230620_30min_v1.nc"]


def test_fetch_cardington_links_file(tmp_path, monkeypatch):
    """Symlink the fetched Cardington file into the model data directory."""
    archive = tmp_path / "archive"
    archive.mkdir()
    source = archive / "cardington_20230620_30min.nc"
    source.write_bytes(b"cardington")

    config = tmp_path / "restricted_cardington_met_office.json"
    config.write_text(json.dumps({"archive_path_template": str(source)}))
    rose_datac = tmp_path / "cycle"

    monkeypatch.setenv("CYLC_TASK_CYCLE_POINT", "20230620T1200Z")
    monkeypatch.setenv("CARDINGTON_INTERVAL", "30min")
    monkeypatch.setenv("CARDINGTON_MODEL_IDENTIFIER", "2")
    monkeypatch.setenv("ROSE_DATAC", str(rose_datac))

    fetch_cardington.fetch_cardington(config)

    output_dir = rose_datac / "data" / "2"
    destinations = list(output_dir.iterdir())
    assert len(destinations) == 1
    assert destinations[0].is_symlink()
    assert destinations[0].resolve() == source


def test_fetch_cardington_missing_file(tmp_path, monkeypatch):
    """Raise a clear error when the restricted archive path has no file."""
    config = tmp_path / "restricted_cardington_met_office.json"
    config.write_text(
        json.dumps(
            {"archive_path_template": str(tmp_path / "missing" / "cardington.nc")}
        )
    )

    monkeypatch.setenv("CYLC_TASK_CYCLE_POINT", "20230620T1200Z")
    monkeypatch.setenv("CARDINGTON_INTERVAL", "30min")
    monkeypatch.setenv("CARDINGTON_MODEL_IDENTIFIER", "2")
    monkeypatch.setenv("ROSE_DATAC", str(tmp_path / "cycle"))

    with pytest.raises(FileNotFoundError, match="No Cardington files found"):
        fetch_cardington.fetch_cardington(config)
