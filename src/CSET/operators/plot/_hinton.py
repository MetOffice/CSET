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

"""Operators to produce various kinds of plot."""

import logging
import re

import iris
import iris.coords
import iris.cube
import iris.exceptions
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

from CSET._common import (
    get_recipe_metadata,
    slugify,
)
from CSET.operators.plot._common import (
    _append_to_plot_index,
    _make_plot_html_page,
    _save_close_figure,
)

logger = logging.getLogger(__name__)

# Use a non-interactive plotting backend.
mpl.use("agg")


def hinton_plot(
    cubes: iris.cube.CubeList, models: list[str], magnitude: bool = False
) -> None:
    """
    Plot a Hinton style triangle/scorecard plot.

    This plot type can be useful for summarising high level information, such as comparing
    how 'skillful' two models are when verified against observations for a variety of metrics,
    as a function of lead-time. A few parameters of the plot style are fixed in function rather
    than customisable by the user as input arguments; many have been designed to automatically
    scale the plot depending on the number of x and y components.

    Parameters
    ----------
    cubes: iris.cube.CubeList
        A iris cubelist, containing at least two cubes of a skill metric to plot (model vs obs). Can
        include multiple variables, in which the plot will automatically scale for. If cubes containing
        a name bootstrap_significance_<var> exist, containing a bool array, then it will also plot whether each
        triangle is significant by using a thick black outline. Each cube should be 1D, with
        forecast_period as the only dimension.
    models: list
        A list of model names to use, where the first one is OBS.
    magnitude: bool
        Option bool when if True, then plot the numerical value difference in two values under each
        triangle.
    """
    # Ignore first entry, as this will always be OBS.
    base_name, other_name = models[1], models[2]

    # Check that all cubes only have one dimension called forecast_period
    for cube in cubes:
        if len(cube.dim_coords) > 1:
            raise ValueError(f"Should only have one dimension coord, {cube}")
        if cube.dim_coords[0].name() != "forecast_period":
            raise ValueError(
                f"Single coord should be forecast_period, not {cube.dim_coords[0].name()}"
            )
        # TODO:  This is temporary, and should be removed when we have a cleaner naming convention of
        # our cubes. This is needed so it knows these phenomena are the same when comparing.
        if cube.long_name == "visibility_including_precipitation_at_screen_level":
            cube.long_name = "visibility_in_air"

    # Separate out base cubes and other cubes.
    base_cubes = iris.cube.CubeList()
    other_cubes = iris.cube.CubeList()
    for c in cubes:
        if c.long_name is not None and c.long_name.startswith(
            "bootstrap_significance_"
        ):
            continue
        if c.attributes["model_name"] == base_name:
            base_cubes.append(c)
        elif c.attributes["model_name"] == other_name:
            other_cubes.append(c)

    # base cubes should be the same length as other cubes, otherwise one is missing a variable.
    if len(base_cubes) != len(other_cubes):
        raise ValueError(
            f"base cubes {base_cubes} are not same number as {other_cubes}"
        )

    # Find common variable names in the two groups.
    base_vars = {cube.long_name for cube in base_cubes if cube.long_name is not None}
    other_vars = {cube.long_name for cube in other_cubes if cube.long_name is not None}
    common_vars = sorted(base_vars & other_vars)

    # Iterate over each variable (row)
    rows = []
    for var in common_vars:
        # Extract cube with matching variable name
        base_cube = next(
            (c for c in base_cubes if c.long_name == var),
            None,
        )

        other_cube = next(
            (c for c in other_cubes if c.long_name == var),
            None,
        )

        # If we can't find a variable in both cubes, then skip
        if base_cube is None or other_cube is None:
            continue

        # Compute difference (1D array)
        # We can already make assumption both on same forecast_periods as checked
        # prior to computing metric.
        diff = other_cube.data - base_cube.data

        # See if there is a significance cube present, if not, set as None.
        sig_cube = next(
            (
                cube
                for cube in cubes
                if cube.long_name.startswith(f"bootstrap_significance_{var}")
            ),
            None,
        )

        # Append row information.
        rows.append(
            {
                "name": var,
                "forecast_periods": base_cube.coord("forecast_period").points,
                "change": diff,
                "significance": sig_cube.data.astype(bool)
                if sig_cube is not None
                else None,
            }
        )

    # For each row, compute standardised anomalies
    for row in rows:
        change = np.asarray(row["change"])

        anoms = change - np.mean(change)

        scale = np.max(np.abs(anoms))

        if scale > 0:
            scaled = anoms / scale
        else:
            scaled = np.zeros_like(anoms)

        row["anoms"] = anoms
        row["scaled"] = scaled

    # Setup colors of triangles
    color_pos = "#7CAE00"
    color_neg = "#7B68EE"

    # Setup cell/text size ratios
    figsize = None
    cell_size_in = 1.5
    text_row_ratio = 0.25

    # Get the number of x and y elements
    ny = len(rows)
    nx = max(len(row["forecast_periods"]) for row in rows)

    # Build non-uniform y coordinates
    tri_height = 1.0
    txt_height = text_row_ratio

    tri_y = []
    txt_y = []
    y_edges = [0.0]

    y = 0.0
    for _j in range(ny):
        tri_y.append(y + tri_height / 2)
        y += tri_height
        y_edges.append(y)

        if magnitude:
            txt_y.append(y + txt_height / 2)
            y += txt_height
            y_edges.append(y)

    total_height = y

    # Dynamic figure size
    if figsize is None:
        width = nx * cell_size_in
        height = total_height * cell_size_in + 2
        figsize = (width, height)

    fig, ax = plt.subplots(figsize=figsize)

    # Setup axes and grid.
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlim(-0.5, nx - 0.5)
    ax.set_ylim(0, total_height)

    longest_row = max(rows, key=lambda row: len(row["forecast_periods"]))

    ax.set_xticks(np.arange(nx))
    ax.set_xticklabels(
        longest_row["forecast_periods"],
        rotation=90,
    )

    ax.set_yticks(tri_y)
    ax.set_yticklabels([row["name"] for row in rows])

    ax.set_xticks(np.arange(-0.5, nx, 1), minor=True)
    ax.set_yticks(y_edges, minor=True)

    ax.set_axisbelow(True)
    ax.grid(which="minor", linestyle=":", linewidth=0.3, color="0.7")
    ax.grid(False, which="major")
    ax.tick_params(which="minor", length=0)

    ax.invert_yaxis()

    # Compute marker scaling (fixed overlap)
    fig.canvas.draw()

    bbox = ax.get_window_extent().transformed(fig.dpi_scale_trans.inverted())
    width_in, height_in = bbox.width, bbox.height

    cell_w = (width_in * fig.dpi) / nx
    cell_h = (height_in * fig.dpi) / total_height
    cell_pixels = min(cell_w, cell_h)

    max_marker_size = (0.6 * cell_pixels) ** 2

    text_fontsize = cell_pixels * 0.15

    # Plot triangles + text
    for j, row in enumerate(rows):
        scaled = row["scaled"]
        anoms = row["anoms"]
        signif = row["significance"]

        for i in range(len(scaled)):
            val = scaled[i]

            if np.isnan(val):
                continue

            size = max_marker_size * abs(val)

            if val >= 0:
                marker = "^"
                color = color_pos
            else:
                marker = "v"
                color = color_neg

            if signif is not None:
                sig = bool(signif[i])
                edgecolor = "black" if sig else "none"
                linewidth = 1.5 if sig else 0.0
            else:
                edgecolor = "none"
                linewidth = 0.0

            ax.scatter(
                i,
                tri_y[j],
                s=size,
                marker=marker,
                c=color,
                edgecolors=edgecolor,
                linewidths=linewidth,
                zorder=3,
                clip_on=True,
            )

            # Text row
            if magnitude:
                mag_val = anoms[i]

                if not np.isnan(mag_val):
                    ax.text(
                        i,
                        txt_y[j],
                        f"{mag_val:.1f}",
                        ha="center",
                        va="center",
                        fontsize=text_fontsize,
                        color="black",
                        zorder=4,
                    )

    # Ensure we have a name for the plot file.
    recipe_title = get_recipe_metadata().get("title", "Hinton")

    # Extract models from recipe_title if it contains a list
    # Expected format: "CRPS Hinton for standard variables for ['OBS', 'MODEL1', 'MODEL2']"
    match = re.search(r"\['([^']+)',\s*'([^']+)',\s*'([^']+)'\]", recipe_title)
    if match:
        base_model = match.group(1)
        model1 = match.group(2)
        model2 = match.group(3)
        recipe_title = f"CRPS Hinton Plot for '{model2}' vs '{model1}' % change relative to '{base_model}'"

    try:
        ncase = base_cube.attributes["number_reference_times"]
        recipe_title = f"{recipe_title} for {ncase} cases"
    except KeyError:
        logger.info("number_references_times already set, skipping.")

    title = f"{recipe_title}"
    filename = slugify(recipe_title)

    ax.set_title(title)
    ax.set_xlabel("Forecast Period (hours)")
    plt.tight_layout()

    # Save plot.
    _save_close_figure(fig, "Hinton", filename)

    # Add file extension.
    plot_filename = f"{filename.rsplit('.', 1)[0]}.png"

    # Add list of plots to plot metadata.
    plot_index = _append_to_plot_index([plot_filename])

    # Make a page to display the plots.
    _make_plot_html_page(plot_index)
