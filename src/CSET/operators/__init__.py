# © Crown copyright, Met Office (2022-2026) and CSET contributors.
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

"""Subpackage contains all of CSET's operators."""

import inspect
import json
import logging
import os
import zipfile
from pathlib import Path

from iris import FUTURE

# Import operators here so they are exported for use by recipes.
import CSET.operators
from CSET._valid_recipe_categories import DEFAULT_METADATA
from CSET.operators import (
    ageofair,
    aggregate,
    aviation,
    collapse,
    constraints,
    convection,
    ensembles,
    feature,
    filters,
    fluxes,
    humidity,
    imageprocessing,
    maths,
    mesoscale,
    misc,
    plot,
    power_spectrum,
    precipitation,
    pressure,
    radar_filter,
    read,
    regrid,
    scoreswrappers,
    significance,
    temperature,
    transect,
    vorticity,
    wind,
    write,
)

# Exported operators & functions to use elsewhere.
__all__ = [
    "ageofair",
    "aggregate",
    "aviation",
    "collapse",
    "constraints",
    "convection",
    "ensembles",
    "execute_recipe",
    "feature",
    "filters",
    "fluxes",
    "get_operator",
    "humidity",
    "imageprocessing",
    "maths",
    "mesoscale",
    "misc",
    "plot",
    "power_spectrum",
    "precipitation",
    "pressure",
    "radar_filter",
    "read",
    "regrid",
    "scoreswrappers",
    "significance",
    "temperature",
    "transect",
    "vorticity",
    "wind",
    "write",
]

logger = logging.getLogger(__name__)

# Stop iris giving a warning whenever it loads something.
FUTURE.datum_support = True
# Stop iris giving a warning whenever it saves something.
FUTURE.save_split_attrs = True
# Accept microsecond precision in iris times.
FUTURE.date_microseconds = True


def get_operator(name: str):
    """Get an operator by its name.

    Parameters
    ----------
    name: str
        The name of the desired operator.

    Returns
    -------
    function
        The named operator.

    Raises
    ------
    ValueError
        If name is not an operator.

    Examples
    --------
    >>> CSET.operators.get_operator("read.read_cubes")
    <function read_cubes at 0x7fcf9353c8b0>
    """
    logger.debug("get_operator(%s)", name)
    try:
        name_sections = name.split(".")
        operator = CSET.operators
        for section in name_sections:
            operator = getattr(operator, section)

        if callable(operator):
            return operator
        else:
            raise TypeError
    except (AttributeError, TypeError) as err:
        raise ValueError(f"Unknown operator: {name}") from err


def _write_metadata(recipe: dict):
    """Write a meta.json file in the CWD."""
    metadata = recipe.copy()
    # Remove steps, as not needed, and might contain non-serialisable types.
    metadata.pop("steps", None)
    # fill missing values with default metadata
    for key, value in DEFAULT_METADATA.items():
        metadata.setdefault(key, value)
    # To remove long variable names with suffix
    if "title" in metadata:
        metadata["title"] = metadata["title"].replace("_for_climate_averaging", "")
        metadata["title"] = metadata["title"].replace("_radiative_timestep", "")
        metadata["title"] = metadata["title"].replace("_maximum_random_overlap", "")
        metadata["title"] = metadata["title"].replace(
            "_for_surface_roughness_length_for_momentum_in_air", ""
        )
        metadata["title"] = metadata["title"].replace(
            "sea_surface_wind_wave_mean_period_from_variance_spectral_density_first_frequency_moment",
            "wave_mean_period_first_moment",
        )
        metadata["title"] = metadata["title"].replace(
            "sea_surface_wind_wave_mean_period_from_variance_spectral_density_second_frequency_moment",
            "wave_mean_period_second_moment",
        )
    with open("meta.json", "wt", encoding="UTF-8") as fp:
        json.dump(metadata, fp, indent=2)


def _step_parser(step: dict, step_input: any) -> str:
    """Execute a recipe step, recursively executing any sub-steps."""
    logger.debug("Executing step: %s", step)
    kwargs = {}
    for key, value in step.items():
        if key == "operator":
            operator = get_operator(value)
            logger.info("operator: %s", value)
        elif isinstance(value, dict) and "operator" in value:
            logger.debug("Recursing into argument: %s", key)
            kwargs[key] = _step_parser(value, step_input)
        else:
            kwargs[key] = value
    logger.debug("args: %s", kwargs)
    logger.debug("step_input: %s", step_input)
    # If first argument of operator is explicitly defined, use that rather
    # than step_input. This is known through introspection of the operator.
    first_arg = next(iter(inspect.signature(operator).parameters.keys()))
    logger.debug("first_arg: %s", first_arg)
    if first_arg not in kwargs:
        logger.debug("first_arg not in kwargs, using step_input.")
        return operator(step_input, **kwargs)
    else:
        logger.debug("first_arg in kwargs.")
        return operator(**kwargs)


def create_diagnostic_archive():
    """Create archive for easy download of plots and data."""
    output_directory: Path = Path.cwd()
    archive_path = output_directory / "diagnostic.zip"
    with zipfile.ZipFile(
        archive_path, "w", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for file in output_directory.rglob("*"):
            # Check the archive doesn't add itself.
            if not file.samefile(archive_path):
                archive.write(file, arcname=file.relative_to(output_directory))


def execute_recipe(
    recipe: dict,
    output_directory: Path,
    style_file: Path | None = None,
    plot_resolution: int | None = None,
    skip_write: bool | None = None,
) -> None:
    """Parse and executes the steps from a recipe file.

    Parameters
    ----------
    recipe: dict
        Parsed recipe.
    output_directory: Path
        Pathlike indicating desired location of output.
    style_file: Path, optional
        Path to a style file.
    plot_resolution: int, optional
        Resolution of plots in dpi.
    skip_write: bool, optional
        Skip saving processed output alongside plots.

    Raises
    ------
    FileNotFoundError
        The recipe or input file cannot be found.
    FileExistsError
        The output directory as actually a file.
    ValueError
        The recipe is not well formed.
    TypeError
        The provided recipe is not a stream or Path.
    """
    # Create output directory.
    try:
        output_directory.mkdir(parents=True, exist_ok=True)
    except (FileExistsError, NotADirectoryError):
        logger.error("Output directory is a file. %s", output_directory)
        raise
    steps = recipe["steps"]

    # Execute the steps in a recipe.
    original_working_directory = Path.cwd()
    try:
        os.chdir(output_directory)
        diagnostic_log = logging.FileHandler(
            filename="CSET.log", mode="w", encoding="UTF-8"
        )
        diagnostic_log.setFormatter(
            logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s")
        )
        logger.addHandler(diagnostic_log)
        # Create metadata file used by some steps.
        if style_file:
            recipe["style_file_path"] = str(style_file)
        if plot_resolution:
            recipe["plot_resolution"] = plot_resolution
        if skip_write:
            recipe["skip_write"] = skip_write
        _write_metadata(recipe)

        # Execute the recipe.
        step_input = None
        for step in steps:
            step_input = _step_parser(step, step_input)
        logger.info("Recipe output:\n%s", step_input)

        logger.info("Creating diagnostic archive.")
        create_diagnostic_archive()
    finally:
        os.chdir(original_working_directory)
