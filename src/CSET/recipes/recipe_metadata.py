"""Fill in the metadata of recipes from their folder and operators, and check it."""

from collections.abc import Iterator
from pathlib import Path

RECIPE_FOLDER = Path(__file__).parent

ALLOWED_METADATA = {
    "category": {"diagnostics", "observations", "verification"},
    "level_type": {"model", "pressure", "surface"},
    "observation_type": {"none", "cardington", "gpm", "nimrod", "point"},
    "plot_type": {
        "histogram",
        "multivariable spatial",
        "power spectrum",
        "quantile-quantile",
        "scatter plot",
        "spatial",
        "spatial difference",
        "structural similarity",
        "time series",
        "transect",
        "transect difference",
        "vector plot",
        "vertical profile",
    },
    "ensemble": {True, False},
    "derived": {True, False},
    "aggregation_type": {"none", "all", "hour of day", "validity time", "lead time"},
}

# Used when neither the recipe nor its folder sets a value.
DEFAULT_METADATA = {
    "ensemble": False,
    "derived": False,
    "aggregation_type": "none",
}

# Metadata for the recipes in each folder, wherever that folder is. Subfolders
# override the folders above them, and recipes override their folder.
FOLDER_METADATA = {
    # Top folders.
    "diagnostics": {"category": "diagnostics", "observation_type": "none"},
    "example_recipes": {
        "category": "diagnostics",
        "level_type": "surface",
        "observation_type": "none",
    },
    "observations": {"category": "observations", "level_type": "surface"},
    "verification": {
        "category": "verification",
        "level_type": "surface",
        "observation_type": "none",
    },
    # Types of level. The loader says which one a generic level is.
    "derived_diagnostics": {"level_type": "surface"},
    "ensembles": {"level_type": "surface", "ensemble": True},
    "extreme_precipitation": {"level_type": "model"},
    "level_fields": {"level_type": "generic_level"},
    "surface_fields": {"level_type": "surface"},
    # Types of observation.
    "cardington": {"observation_type": "cardington"},
    "gpm": {"observation_type": "gpm"},
    "model_vs_obs": {"observation_type": "point"},
    "nimrod": {"observation_type": "nimrod"},
    "point_observations": {"observation_type": "point"},
}

# Loaders ask for model levels using one of these coordinates.
MODEL_LEVEL_COORDINATES = {"model_level_number", "full_levels", "half_levels"}

# Operators that always make the same type of plot.
PLOT_OPERATORS = {
    "plot.plot_histogram_series": "histogram",
    "plot.plot_line_series": "time series",
    "plot.plot_scatter_series": "scatter plot",
    "plot.plot_vertical_line_series": "vertical profile",
    "plot.qq_plot": "quantile-quantile",
    "plot.spatial_multi_pcolormesh_plot": "multivariable spatial",
    "plot.vector_plot": "vector plot",
}


def get_operators(steps: object) -> Iterator[str]:
    """Get the name of every operator in a recipe's steps, including nested ones."""
    if isinstance(steps, dict):
        if "operator" in steps:
            yield steps["operator"]
        steps = list(steps.values())
    if isinstance(steps, list):
        for step in steps:
            yield from get_operators(step)


def infer_plot_type(recipe: dict) -> str | None:
    """Work out the plot type from a recipe's operators, or None if it can't be."""
    operators = set(get_operators(recipe["steps"]))
    if any("structural_similarity" in operator for operator in operators):
        return "structural similarity"
    if any("power_spectrum" in operator for operator in operators):
        return "power spectrum"
    if operators & {"plot.spatial_contour_plot", "plot.spatial_pcolormesh_plot"}:
        plot_type = "transect" if "transect.calc_transect" in operators else "spatial"
        return plot_type + " difference" * ("misc.difference" in operators)
    for operator, plot_type in PLOT_OPERATORS.items():
        if operator in operators:
            return plot_type
    return None


def complete_metadata(recipe: dict, path: Path, variables: dict) -> None:
    """Add a recipe's metadata to it, or raise a ValueError if any isn't valid.

    This changes the recipe in place. Values already in the recipe are used
    first. Otherwise the plot type comes from its operators, and everything else
    from the folders it is in or the defaults.
    """
    meta = DEFAULT_METADATA | {"plot_type": infer_plot_type(recipe)}
    for folder in path.relative_to(RECIPE_FOLDER).parts[:-1]:
        meta.update(FOLDER_METADATA.get(folder, {}))
    meta.update({key: recipe[key] for key in ALLOWED_METADATA if key in recipe})

    if meta.get("level_type") == "generic_level":
        for variable in ("LEVELTYPE", "VERTICAL_COORDINATE"):
            if variable in variables:
                meta["level_type"] = variables[variable]
    if meta.get("level_type") in MODEL_LEVEL_COORDINATES:
        meta["level_type"] = "model"

    for key, allowed in ALLOWED_METADATA.items():
        if meta.get(key) not in allowed:
            raise ValueError(
                f"{path.name}: {key} is {meta.get(key)!r}, "
                f"but must be in {sorted(allowed)}"
            )
    recipe.update(meta)
