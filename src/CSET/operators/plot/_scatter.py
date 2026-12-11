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

import iris
import iris.coords
import iris.cube
import iris.exceptions
import iris.plot as iplt
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from iris.cube import Cube

from CSET._common import (
    get_recipe_metadata,
    iter_maybe,
    slugify,
)
from CSET.operators._utils import (
    check_sequence_coordinate,
    check_single_cube,
    check_stamp_coordinate,
    ensure_common_time_points,
    fully_equalise_attributes,
    get_cube_yxcoordname,
    get_num_models,
    validate_cube_shape,
)
from CSET.operators.collapse import collapse
from CSET.operators.plot._colormaps import (
    get_model_colors_map,
)
from CSET.operators.plot._common import (
    _append_to_plot_index,
    _find_matched_slices,
    _make_plot_html_page,
    _save_close_figure,
    _set_axis_range,
    _set_title_and_filename,
)
from CSET.operators.regrid import regrid_onto_cube

logger = logging.getLogger(__name__)

# Use a non-interactive plotting backend.
mpl.use("agg")


def plot_scatter_series(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    filename: str | None = None,
    sequence_coordinate: str = "time",
    stamp_coordinate: str = "realization",
    hexbin: bool = False,
    **kwargs,
) -> iris.cube.Cube | iris.cube.CubeList:
    """Plot a scatter plot for each sequence coordinate provided.

    A scatter plot can be plotted, but if the sequence_coordinate (i.e. time)
    is present then a sequence of plots will be produced using the time slider
    functionality to scroll through scatter against time. If a
    stamp_coordinate is present then postage stamp plots will be produced. If
    stamp_coordinate and single_plot is True, all postage stamp plots will be
    plotted in a single plot instead of separate postage stamp plots.

    Parameters
    ----------
    cubes: Cube | iris.cube.CubeList
        Iris cube or CubeList of the data to plot. It should have a single dimension other
        than the stamp coordinate.
        The cubes should cover the same phenomenon i.e. all cubes contain temperature data.
        We do not support different data such as temperature and humidity in the same CubeList for plotting.
    filename: str, optional
        Name of the plot to write, used as a prefix for plot sequences. Defaults
        to the recipe name.
    sequence_coordinate: str, optional
        Coordinate about which to make a plot sequence. Defaults to ``"time"``.
        This coordinate must exist in the cube and will be used for the time
        slider.
    stamp_coordinate: str, optional
        Coordinate about which to plot postage stamp plots. Defaults to
        ``"realization"``.
    hexbin: bool, optional
        If True, generate hexbin comparison plot.
        If False, generate point-by-point scatter plot.

    Returns
    -------
    iris.cube.Cube | iris.cube.CubeList
        The original Cube or CubeList (so further operations can be applied).
        Plotted data.

    Raises
    ------
    ValueError
        If the cube doesn't have the right dimensions.
    TypeError
        If the cube isn't a Cube or CubeList.
    """
    recipe_title = get_recipe_metadata().get("title", "Scatter")

    cubes = iter_maybe(cubes)

    # Internal plotting function.
    plotting_func = _plot_and_save_scatter_series

    num_models = get_num_models(cubes)

    validate_cube_shape(cubes, num_models)

    check_sequence_coordinate(cubes, sequence_coordinate)

    vmin, vmax = _set_axis_range(cubes)

    # Require >1 models to compare on scatter plot
    if num_models > 1:
        cube_iterables = _find_matched_slices(cubes, sequence_coordinate)
    else:
        raise ValueError(
            "Scatter plot series requires multiple number of models in input data."
        )

    plot_index = []
    nplot = np.size(cubes[0].coord(sequence_coordinate).points)
    # Create a plot for each value of the sequence coordinate. Allowing for
    # multiple cubes in a CubeList to be plotted in the same plot for similar
    # sequence values. Passing a CubeList into the internal plotting function
    # for similar values of the sequence coordinate. cube_slice can be an
    # iris.cube.Cube or an iris.cube.CubeList.
    for cube_slice in cube_iterables:
        single_cube = cube_slice
        if isinstance(cube_slice, iris.cube.CubeList):
            single_cube = cube_slice[0]

        # Ensure valid stamp coordinate in cube dimensions
        if stamp_coordinate == "realization":
            stamp_coordinate = check_stamp_coordinate(single_cube)
        # Set plot titles and filename, based on sequence coordinate
        seq_coord = single_cube.coord(sequence_coordinate)
        # Use time coordinate in title and filename if single histogram output.
        if sequence_coordinate == "realization" and nplot == 1:
            seq_coord = single_cube.coord("time")
        # Use station name in title and filename if model vs obs comparison
        if sequence_coordinate == "station":
            seq_coord = single_cube.coord("Station_Name")

        plot_title, plot_filename = _set_title_and_filename(
            seq_coord, nplot, recipe_title, filename
        )

        # Do the actual plotting.
        plotting_func(
            cube_slice,
            filename=plot_filename,
            stamp_coordinate=stamp_coordinate,
            title=plot_title,
            vmin=vmin,
            vmax=vmax,
            hexbin=hexbin,
        )
        plot_index.append(plot_filename)

    # Add list of plots to plot metadata.
    complete_plot_index = _append_to_plot_index(plot_index)

    # Make a page to display the plots.
    _make_plot_html_page(complete_plot_index)

    return cubes


def scatter_plot(
    cube_x: iris.cube.Cube | iris.cube.CubeList,
    cube_y: iris.cube.Cube | iris.cube.CubeList,
    filename: str | None = None,
    one_to_one: bool = True,
    **kwargs,
) -> iris.cube.CubeList:
    """Plot a scatter plot between two variables.

    Both cubes must be 1D.

    Parameters
    ----------
    cube_x: Cube | CubeList
        1 dimensional Cube of the data to plot on y-axis.
    cube_y: Cube | CubeList
        1 dimensional Cube of the data to plot on x-axis.
    filename: str, optional
        Filename of the plot to write.
    one_to_one: bool, optional
        If True a 1:1 line is plotted; if False it is not. Default is True.

    Returns
    -------
    cubes: CubeList
        CubeList of the original x and y cubes for further processing.

    Raises
    ------
    ValueError
        If the cube doesn't have the right dimensions and cubes not the same
        size.
    TypeError
        If the cube isn't a single cube.

    Notes
    -----
    Scatter plots are used for determining if there is a relationship between
    two variables. Positive relations have a slope going from bottom left to top
    right; Negative relations have a slope going from top left to bottom right.
    """
    # Iterate over all cubes in cube or CubeList and plot.
    for cube_iter in iter_maybe(cube_x):
        # Check cubes are correct shape.
        cube_iter = check_single_cube(cube_iter)
        if cube_iter.ndim > 1:
            raise ValueError("cube_x must be 1D.")

    # Iterate over all cubes in cube or CubeList and plot.
    for cube_iter in iter_maybe(cube_y):
        # Check cubes are correct shape.
        cube_iter = check_single_cube(cube_iter)
        if cube_iter.ndim > 1:
            raise ValueError("cube_y must be 1D.")

    # Ensure we have a name for the plot file.
    recipe_title = get_recipe_metadata().get("title", "Scatter_plot")
    title = f"{recipe_title}"

    if filename is None:
        filename = slugify(recipe_title)

    # Add file extension.
    plot_filename = f"{filename.rsplit('.', 1)[0]}.png"

    # Do the actual plotting.
    _plot_and_save_scatter_plot(cube_x, cube_y, plot_filename, title, one_to_one)

    # Add list of plots to plot metadata.
    plot_index = _append_to_plot_index([plot_filename])

    # Make a page to display the plots.
    _make_plot_html_page(plot_index)

    return iris.cube.CubeList([cube_x, cube_y])


def qq_plot(
    cubes: iris.cube.CubeList,
    coordinates: list[str],
    percentiles: list[float],
    model_names: list[str],
    filename: str | None = None,
    one_to_one: bool = True,
    **kwargs,
) -> iris.cube.CubeList:
    """Plot a Quantile-Quantile plot between two models for common time points.

    The cubes will be normalised by collapsing each cube to its percentiles. Cubes are
    collapsed within the operator over all specified coordinates such as
    grid_latitude, grid_longitude, vertical levels, but also realisation representing
    ensemble members to ensure a 1D cube (array).

    Parameters
    ----------
    cubes: iris.cube.CubeList
        Two cubes of the same variable with different models.
    coordinate: list[str]
        The list of coordinates to collapse over. This list should be
        every coordinate within the cube to result in a 1D cube around
        the percentile coordinate.
    percent: list[float]
        A list of percentiles to appear in the plot.
    model_names: list[str]
        A list of model names to appear on the axis of the plot.
    filename: str, optional
        Filename of the plot to write.
    one_to_one: bool, optional
        If True a 1:1 line is plotted; if False it is not. Default is True.

    Raises
    ------
    ValueError
        When the cubes are not compatible.

    Notes
    -----
    The quantile-quantile plot is a variant on the scatter plot representing
    two datasets by their quantiles (percentiles) for common time points.
    This plot does not use a theoretical distribution to compare against, but
    compares percentiles of two datasets. This plot does
    not use all raw data points, but plots the selected percentiles (quantiles) of
    each variable instead for the two datasets, thereby normalising the data for a
    direct comparison between the selected percentiles of the two dataset distributions.

    Quantile-quantile plots are valuable for comparing against
    observations and other models. Identical percentiles between the variables
    will lie on the one-to-one line implying the values correspond well to each
    other. Where there is a deviation from the one-to-one line a range of
    possibilities exist depending on how and where the data is shifted (e.g.,
    Wilks 2011 [Wilks2011]_).

    For distributions above the one-to-one line the distribution is left-skewed;
    below is right-skewed. A distinct break implies a bimodal distribution, and
    closer values/values further apart at the tails imply poor representation of
    the extremes.

    """
    # Check cubes using same functionality as the difference operator.
    if len(cubes) != 2:
        raise ValueError("cubes should contain exactly 2 cubes.")
    base: Cube = cubes.extract_cube(iris.AttributeConstraint(cset_comparison_base=1))
    other: Cube = cubes.extract_cube(
        iris.Constraint(
            cube_func=lambda cube: "cset_comparison_base" not in cube.attributes
        )
    )

    # Get spatial coord names.
    base_lat_name, base_lon_name = get_cube_yxcoordname(base)
    other_lat_name, other_lon_name = get_cube_yxcoordname(other)

    # Ensure cubes to compare are on common differencing grid.
    # This is triggered if either
    #      i) latitude and longitude shapes are not the same. Note grid points
    #         are not compared directly as these can differ through rounding
    #         errors.
    #     ii) or variables are known to often sit on different grid staggering
    #         in different models (e.g. cell center vs cell edge), as is the case
    #         for UM and LFRic comparisons.
    # In future greater choice of regridding method might be applied depending
    # on variable type. Linear regridding can in general be appropriate for smooth
    # variables. Care should be taken with interpretation of differences
    # given this dependency on regridding.
    if (
        base.coord(base_lat_name).shape != other.coord(other_lat_name).shape
        or base.coord(base_lon_name).shape != other.coord(other_lon_name).shape
    ) or (
        base.long_name
        in [
            "eastward_wind_at_10m",
            "northward_wind_at_10m",
            "northward_wind_at_cell_centres",
            "eastward_wind_at_cell_centres",
            "zonal_wind_at_pressure_levels",
            "meridional_wind_at_pressure_levels",
            "potential_vorticity_at_pressure_levels",
            "vapour_specific_humidity_at_pressure_levels_for_climate_averaging",
        ]
    ):
        logger.debug("Linear regridding base cube to other grid to compute differences")
        base = regrid_onto_cube(base, other, method="Linear")

    # Extract just common time points.
    # raise value error if no shared time
    ensure_common_time_points(base, other)

    # Equalise attributes so we can merge.
    fully_equalise_attributes([base, other])
    logger.debug("Base: %s\nOther: %s", base, other)

    # Collapse cubes.
    base = collapse(
        base,
        coordinate=coordinates,
        method="PERCENTILE",
        additional_percent=percentiles,
    )
    other = collapse(
        other,
        coordinate=coordinates,
        method="PERCENTILE",
        additional_percent=percentiles,
    )

    # Ensure we have a name for the plot file.
    recipe_title = get_recipe_metadata().get("title", "QQ_plot")
    title = f"{recipe_title}"

    if filename is None:
        filename = slugify(recipe_title)

    # Add file extension.
    plot_filename = f"{filename.rsplit('.', 1)[0]}.png"

    # Do the actual plotting on a scatter plot
    _plot_and_save_scatter_plot(
        base, other, plot_filename, title, one_to_one, model_names
    )

    # Add list of plots to plot metadata.
    plot_index = _append_to_plot_index([plot_filename])

    # Make a page to display the plots.
    _make_plot_html_page(plot_index)

    return iris.cube.CubeList([base, other])


def _plot_and_save_scatter_plot(
    cube_x: iris.cube.Cube | iris.cube.CubeList,
    cube_y: iris.cube.Cube | iris.cube.CubeList,
    filename: str,
    title: str,
    one_to_one: bool,
    model_names: list[str] | None = None,
    **kwargs,
):
    """Plot and save a 2D scatter plot.

    Parameters
    ----------
    cube_x: Cube | CubeList
        1 dimensional Cube or CubeList of the data to plot on x-axis.
    cube_y: Cube | CubeList
        1 dimensional Cube or CubeList of the data to plot on y-axis.
    filename: str
        Filename of the plot to write.
    title: str
        Plot title.
    one_to_one: bool
        Whether a 1:1 line is plotted.
    """
    fig = plt.figure(figsize=(10, 10), facecolor="w", edgecolor="k")
    # plot the cube_x and cube_y 1D fields as a scatter plot. If they are CubeLists this ensures
    # to pair each cube from cube_x with the corresponding cube from cube_y, allowing to iterate
    # over the pairs simultaneously.

    # Ensure cube_x and cube_y are iterable
    cube_x_iterable = iter_maybe(cube_x)
    cube_y_iterable = iter_maybe(cube_y)

    for cube_x_iter, cube_y_iter in zip(cube_x_iterable, cube_y_iterable, strict=True):
        iplt.scatter(cube_x_iter, cube_y_iter)
    if one_to_one is True:
        plt.plot(
            [
                np.nanmin([np.nanmin(cube_y.data), np.nanmin(cube_x.data)]),
                np.nanmax([np.nanmax(cube_y.data), np.nanmax(cube_x.data)]),
            ],
            [
                np.nanmin([np.nanmin(cube_y.data), np.nanmin(cube_x.data)]),
                np.nanmax([np.nanmax(cube_y.data), np.nanmax(cube_x.data)]),
            ],
            "k",
            linestyle="--",
        )
    ax = plt.gca()

    # Add some labels and tweak the style.
    if model_names is None:
        ax.set_xlabel(f"{cube_x[0].name()} / {cube_x[0].units}", fontsize=14)
        ax.set_ylabel(f"{cube_y[0].name()} / {cube_y[0].units}", fontsize=14)
    else:
        # Add the model names, these should be order of base (x) and other (y).
        ax.set_xlabel(
            f"{model_names[0]}_{cube_x[0].name()} / {cube_x[0].units}", fontsize=14
        )
        ax.set_ylabel(
            f"{model_names[1]}_{cube_y[0].name()} / {cube_y[0].units}", fontsize=14
        )
    ax.set_title(title, fontsize=16)
    ax.ticklabel_format(axis="y", useOffset=False)
    ax.tick_params(axis="x", labelrotation=15)
    ax.tick_params(axis="both", labelsize=12)
    ax.autoscale()

    # Save plot.
    _save_close_figure(fig, "scatter", filename)


def _plot_and_save_scatter_series(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    filename: str,
    title: str,
    vmin: float,
    vmax: float,
    hexbin: bool,
    **kwargs,
):
    """Plot and save a scatter plot series.

    Parameters
    ----------
    cubes: Cube or CubeList
        2 dimensional Cube or CubeList of the data to plot as scatter.
    filename: str
        Filename of the plot to write.
    title: str
        Plot title.
    vmin: float
        minimum for colorbar
    vmax: float
        maximum for colorbar
    hexbin: bool
        Flag to set output scatter generated as a hexbin frequency distribution plot of 2 cubes on single plot.
        Else scatter of all points, with potential to overplot many comparisons on same plot.
    """
    if hexbin:
        # Check cubes using same functionality as the difference operator.
        if len(cubes) != 2:
            raise ValueError(
                "Cubes should contain exactly 2 cubes for hexbin plotting."
            )
        title = title.replace("scatter", "hexbin")
        filename = filename.replace("scatter", "hexbin")

    fig = plt.figure(figsize=(10, 10), facecolor="w", edgecolor="k")
    ax = plt.gca()

    model_colors_map = get_model_colors_map(cubes)

    percentiles = np.arange(0, 100, 5)
    percentiles[0] = 1
    percentiles[-1] = 99
    quantiles = iris.cube.CubeList()

    # Loop through all output cubes for both data points and overplotting quantiles.
    # Set indexing of nplot to avoid plotting 1:1 scatter of cubes[0] vs cubes[0]
    for plottype in ["points", "quantiles"]:
        nplot = 0
        for cube in iter_maybe(cubes):
            label = None
            color = "black"
            if model_colors_map:
                label = cube.attributes.get("model_name")
                color = model_colors_map[label]

            # Plot all data points
            if plottype == "points":
                if nplot > 0:
                    if hexbin:
                        hb = plt.hexbin(
                            cubes[0].data.flatten(),
                            cube.data.flatten(),
                            alpha=0.3,
                            gridsize=100,
                            mincnt=1,
                        )
                    else:
                        plt.scatter(
                            cubes[0].data.flatten(),
                            cube.data.flatten(),
                            color=color,
                            marker="+",
                            label=None,
                            alpha=0.3,
                        )

            elif plottype == "quantiles":
                # Construct Q-Q plot
                quantiles.append(
                    cube.collapsed(
                        cube.coords(dim_coords=True),
                        iris.analysis.PERCENTILE,
                        percent=percentiles,
                    )
                )
                if nplot > 0:
                    iplt.scatter(
                        quantiles[0],
                        quantiles[-1],
                        color=color,
                        marker="o",
                        label=label,
                        edgecolors="black",
                    )

            nplot = nplot + 1

    # Add some labels and tweak the style.
    ax.set_title(title, fontsize=16)
    ax.set_xlabel(
        f"{iter_maybe(cubes)[0].name()} / {iter_maybe(cubes)[0].units}", fontsize=14
    )
    ax.set_ylabel(
        f"{iter_maybe(cubes)[1].name()} / {iter_maybe(cubes)[1].units}", fontsize=14
    )
    ax.tick_params(axis="both", labelsize=12)
    ax.autoscale()

    # Set 1:1 line and equal axes if scatter plot of common cube names
    nameA = iter_maybe(cubes)[0].name()
    nameB = iter_maybe(cubes)[1].name()
    if any(part in nameB.split("_") for part in nameA.split("_")):
        lims = [
            np.min([ax.get_xlim(), ax.get_ylim()]),  # min of both axes
            np.max([ax.get_xlim(), ax.get_ylim()]),  # max of both axes
        ]
        ax.plot(lims, lims, "k-", alpha=0.75, zorder=0)
        ax.set_aspect("equal")
        ax.set_xlim(lims)
        ax.set_ylim(lims)

    # Overlay grid-lines onto scatter plot.
    ax.grid(linestyle="--", color="grey", linewidth=1)
    if model_colors_map:
        ax.legend(loc="upper left", ncol=1, frameon=True, fontsize=16)

    # Add colorbar if hexbin output
    if hexbin:
        cb = plt.colorbar(
            hb, orientation="horizontal", location="bottom", pad=0.08, shrink=0.7
        )
        cb.set_label("Number of data points", size=12)

    # Save plot.
    _save_close_figure(fig, "scatter", filename)
