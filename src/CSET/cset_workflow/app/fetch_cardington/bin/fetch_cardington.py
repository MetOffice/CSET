#!/usr/bin/env python3

"""Retrieve Cardington surface observation NetCDF files."""

import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from CSET.cset_workflow.app.fetch_fcst.bin.fetch_data import (
    FilesystemFileRetriever,
    _template_file_path,
)

logger = logging.getLogger(__name__)

RESTRICTED_CONFIG_PATH = (
    Path(__file__).parent.parent / "file" / "restricted_cardington_met_office.json"
)


def _load_path_template(config_path: Path | None = None) -> str:
    """Load the site-specific Cardington archive path template."""
    path = config_path or RESTRICTED_CONFIG_PATH
    if not path.is_file():
        raise FileNotFoundError(
            f"Restricted Cardington configuration is missing: {path}"
        )
    with path.open("rt") as config_file:
        config = json.load(config_file)
    try:
        return config["archive_path_template"]
    except KeyError as err:
        raise KeyError(
            "Restricted Cardington configuration must contain archive_path_template"
        ) from err


def _template_cardington_paths(
    template: str, cycle_point: str, interval: str
) -> list[str]:
    """Fill the Cardington archive path template for one cycle."""
    try:
        if cycle_point.endswith("Z") and "T" in cycle_point and "-" not in cycle_point:
            cycle = datetime.strptime(cycle_point, "%Y%m%dT%H%MZ")
        else:
            cycle = datetime.fromisoformat(cycle_point)
    except ValueError as err:
        raise ValueError(f"Invalid Cylc cycle point: {cycle_point}") from err

    filled = template.replace("{interval}", interval)
    filled = filled.replace("{CARDINGTON_INTERVAL}", interval)
    return _template_file_path(
        filled,
        "validity",
        cycle,
        timedelta(hours=1),
        timedelta(),
        timedelta(days=1),
    )


def fetch_cardington(config_path: Path | None = None) -> None:
    """Symlink matching Cardington files into the cycle observation directory."""
    cycle_point = os.environ["CYLC_TASK_CYCLE_POINT"]
    interval = os.environ["CARDINGTON_INTERVAL"]
    model_identifier = os.environ["CARDINGTON_MODEL_IDENTIFIER"]
    rose_datac = Path(os.environ["ROSE_DATAC"])

    template = _load_path_template(config_path)
    paths = _template_cardington_paths(template, cycle_point, interval)
    if not paths:
        raise FileNotFoundError(
            f"No Cardington paths generated for archive template: {template}"
        )

    output_dir = rose_datac / "data" / model_identifier
    output_dir.mkdir(parents=True, exist_ok=True)

    with FilesystemFileRetriever() as retriever:
        files_found = [retriever.get_file(path, str(output_dir)) for path in paths]
    if not any(files_found):
        raise FileNotFoundError(
            "No Cardington files found matching archive paths:\n" + "\n".join(paths)
        )


if __name__ == "__main__":
    fetch_cardington()
