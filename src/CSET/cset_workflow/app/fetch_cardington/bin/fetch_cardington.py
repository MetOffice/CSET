#!/usr/bin/env python3

"""Retrieve Cardington surface observation NetCDF files."""

import glob
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

logging.basicConfig(
    level=os.getenv("LOGLEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
    stream=sys.stdout,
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


def _template_cardington_path(template: str, cycle_point: str, interval: str) -> str:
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
    return cycle.strftime(filled)


def fetch_cardington(config_path: Path | None = None) -> None:
    """Symlink matching Cardington files into the cycle observation directory."""
    cycle_point = os.environ["CYLC_TASK_CYCLE_POINT"]
    interval = os.environ["CARDINGTON_INTERVAL"]
    model_identifier = os.environ["CARDINGTON_MODEL_IDENTIFIER"]
    rose_datac = Path(os.environ["ROSE_DATAC"])

    template = _load_path_template(config_path)
    path_template = _template_cardington_path(template, cycle_point, interval)
    matching_files = sorted(
        Path(path) for path in glob.glob(os.path.expandvars(path_template))
    )
    if not matching_files:
        raise FileNotFoundError(
            f"No Cardington files found matching archive path: {path_template}"
        )

    output_dir = rose_datac / "data" / model_identifier
    output_dir.mkdir(parents=True, exist_ok=True)

    for source in matching_files:
        destination = output_dir / source.name
        if destination.is_symlink() or destination.exists():
            destination.unlink()
        os.symlink(source.absolute(), destination)
        logger.info("Linked Cardington file %s -> %s", source, destination)


if __name__ == "__main__":
    fetch_cardington()
