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
import math

import iris
import iris.coords
import iris.cube
import iris.exceptions
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

from CSET._common import (
    get_recipe_metadata,
    iter_maybe,
)
from CSET.operators._utils import (
    check_sequence_coordinate,
    check_stamp_coordinate,
    get_num_models,
    validate_cube_shape,
)
from CSET.operators.plot._colormaps import (
    get_model_colors_map,
)
from CSET.operators.plot._common import (
    _append_to_plot_index,
    _find_matched_slices,
    _make_plot_html_page,
    _save_close_figure,
    _set_axis_range,
    _set_postage_stamp_title,
    _set_title_and_filename,
)

logger = logging.getLogger(__name__)

# Use a non-interactive plotting backend.
mpl.use("agg")


def plot_histogram_series(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    filename: str | None = None,
    sequence_coordinate: str = "time",
    stamp_coordinate: str = "realization",
    single_plot: bool = False,
    **kwargs,
) -> iris.cube.Cube | iris.cube.CubeList:
    """Plot a histogram plot for each vertical level provided.

    A histogram plot can be plotted, but if the sequence_coordinate (i.e. time)
    is present then a sequence of plots will be produced using the time slider
    functionality to scroll through histograms against time. If a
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
    single_plot: bool, optional
        If True, all postage stamp plots will be plotted in a single plot. If
        False, each postage stamp plot will be plotted separately. Is only valid
        if stamp_coordinate exists and has more than a single point.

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
    recipe_title = get_recipe_metadata().get("title", "Histogram")

    cubes = iter_maybe(cubes)

    # Internal plotting function.
    plotting_func = _plot_and_save_histogram_series

    num_models = get_num_models(cubes)

    validate_cube_shape(cubes, num_models)

    # If several histograms are plotted, check sequence_coordinate
    check_sequence_coordinate(cubes, sequence_coordinate)

    # Get axis minimum and maximum from levels information.
    # If no levels set, derive minima and maxima from data in CubeList.
    vmin, vmax = _set_axis_range(cubes)

    # Make postage stamp plots if stamp_coordinate exists and has more than a
    # single point. If single_plot is True:
    # -- all postage stamp plots will be plotted in a single plot instead of
    # separate postage stamp plots.
    # -- model names (hidden in cube attrs) are ignored, that is stamp plots are
    # produced per single model only
    if num_models == 1:
        if (
            stamp_coordinate in [c.name() for c in cubes[0].coords()]
            and cubes[0].coord(stamp_coordinate).shape[0] > 1
        ):
            if single_plot:
                plotting_func = (
                    _plot_and_save_postage_stamps_in_single_plot_histogram_series
                )
            else:
                plotting_func = _plot_and_save_postage_stamp_histogram_series
        cube_iterables = cubes[0].slices_over(sequence_coordinate)
    else:
        cube_iterables = _find_matched_slices(cubes, sequence_coordinate)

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
        )
        plot_index.append(plot_filename)

    # Add list of plots to plot metadata.
    complete_plot_index = _append_to_plot_index(plot_index)

    # Make a page to display the plots.
    _make_plot_html_page(complete_plot_index)

    return cubes


def _plot_and_save_histogram_series(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    filename: str,
    title: str,
    vmin: float,
    vmax: float,
    **kwargs,
):
    """Plot and save a histogram series.

    Parameters
    ----------
    cubes: Cube or CubeList
        2 dimensional Cube or CubeList of the data to plot as histogram.
    filename: str
        Filename of the plot to write.
    title: str
        Plot title.
    vmin: float
        minimum for colorbar
    vmax: float
        maximum for colorbar
    """
    fig = plt.figure(figsize=(10, 10), facecolor="w", edgecolor="k")
    ax = plt.gca()

    model_colors_map = get_model_colors_map(cubes)

    # Set default that histograms will produce probability density function
    # at each bin (integral over range sums to 1).
    is_feature = "feature" in (cubes[0].long_name or "")
    if is_feature:
        density = False
    else:
        density = True

    for cube in iter_maybe(cubes):
        # Easier to check title (where var name originates)
        # than seeing if long names exist etc.
        # Exception case, where distribution better fits log scales/bins.
        if (
            ("surface_microphysical" in title)
            or ("rain accumulation" in title)
            or ("Rainfall rate Composite" in title)
            or ("Nimrod_5min" in title)
        ):
            if "amount" in title:
                # Compute histogram following Klingaman et al. (2017): ASoP
                bin2 = np.exp(np.log(0.02) + 0.1 * np.linspace(0, 99, 100))
                bins = np.pad(bin2, (1, 0), "constant", constant_values=0)
                density = False
            else:
                bins = 10.0 ** (
                    np.arange(-10, 27, 1) / 10.0
                )  # Suggestion from RMED toolbox.
                bins = np.insert(bins, 0, 0)
                ax.set_yscale("log")
            vmin = bins[1]
            vmax = bins[-1]  # Manually set vmin/vmax to override json derived value.
            ax.set_xscale("log")
        elif "lightning" in title:
            bins = [0, 1, 2, 3, 4, 5]
        elif "feature_size" in (cubes[0].long_name or ""):
            bins = np.linspace(0, 500, 51)
        elif is_feature := "feature_effective_diameter" in (cubes[0].long_name or ""):
            # TODO: use grid_spacing attribute in cubes to find min bin size
            # for effective diameter, rather than being hard coded
            # Modified from RMED toolbox
            bins = 10 ** (np.arange(0, 5.28, 0.12))
            bins = np.insert(bins, 0, 0)
            vmin = bins[1]
            vmax = bins[-1]
        elif any(
            s in (cubes[0].long_name or "") for s in ("feature_mean", "feature_max")
        ):
            # From RMED toolbox
            bins = 10 ** (np.arange(-1, 2.7, 0.12))
            bins = np.insert(bins, 0, 0)
            vmin = bins[1]
            vmax = bins[-1]
        else:
            bins = np.linspace(vmin, vmax, 51)
        logger.debug(
            "Plotting histogram with %s bins %s - %s.",
            np.size(bins),
            np.min(bins),
            np.max(bins),
        )

        if is_feature:
            ax.set_yscale("log")
            ax.set_xscale("log")

        # Reshape cube data into a single array to allow for a single histogram.
        # Otherwise we plot xdim histograms stacked.
        cube_data_1d = (cube.data).flatten()

        label = None
        color = "black"
        if model_colors_map:
            label = cube.attributes.get("model_name")
            color = model_colors_map[label]
        x, y = np.histogram(cube_data_1d, bins=bins, density=density)

        # Compute area under curve.
        if (
            ("surface_microphysical" in title and "amount" in title)
            or ("rain_accumulation" in title)
            or ("Rainfall rate Composite" in title)
            or ("Nimrod_5min" in title)
        ):
            bin_mean = (bins[:-1] + bins[1:]) / 2.0
            x = x * bin_mean / x.sum()
            x = x[1:]
            y = y[1:]

        ax.plot(
            y[:-1], x, color=color, linewidth=3, marker="o", markersize=6, label=label
        )

    # Add some labels and tweak the style.
    ax.set_title(title, fontsize=16)
    ax.set_xlabel(
        f"{iter_maybe(cubes)[0].name()} / {iter_maybe(cubes)[0].units}", fontsize=14
    )
    ax.set_ylabel("Normalised probability density", fontsize=14)
    if (
        ("surface_microphysical" in title and "amount" in title)
        or ("rain accumulation" in title)
        or ("Nimrod_5min" in title)
    ):
        ax.set_ylabel(
            f"Contribution to mean ({iter_maybe(cubes)[0].units})", fontsize=14
        )
    if is_feature:
        ax.set_ylabel("Frequency", fontsize=14)

    try:
        ax.set_xlim(vmin, vmax)
    except ValueError:
        pass
    ax.tick_params(axis="both", labelsize=12)

    # Overlay grid-lines onto histogram plot.
    ax.grid(linestyle="--", color="grey", linewidth=1)
    if model_colors_map:
        ax.legend(loc="best", ncol=1, frameon=True, fontsize=16)

    # Save plot.
    _save_close_figure(fig, "histogram", filename)


def _plot_and_save_postage_stamp_histogram_series(
    cube: iris.cube.Cube,
    filename: str,
    title: str,
    stamp_coordinate: str,
    vmin: float,
    vmax: float,
    **kwargs,
):
    """Plot and save postage (ensemble members) stamps for a histogram series.

    Parameters
    ----------
    cube: Cube
        2 dimensional Cube of the data to plot as histogram.
    filename: str
        Filename of the plot to write.
    title: str
        Plot title.
    stamp_coordinate: str
        Coordinate that becomes different plots.
    vmin: float
        minimum for pdf x-axis
    vmax: float
        maximum for pdf x-axis
    """
    # Use the smallest square grid that will fit the members.
    nmember = len(cube.coord(stamp_coordinate).points)
    grid_rows = int(math.sqrt(nmember))
    grid_size = math.ceil(nmember / grid_rows)

    fig = plt.figure(
        figsize=(10, 10 * max(grid_rows / grid_size, 0.5)), facecolor="w", edgecolor="k"
    )
    # Make a subplot for each member.
    for member, subplot in zip(
        cube.slices_over(stamp_coordinate),
        range(1, grid_size * grid_rows + 1),
        strict=False,
    ):
        # Implicit interface is much easier here, due to needing to have the
        # cartopy GeoAxes generated.
        plt.subplot(grid_rows, grid_size, subplot)
        # Reshape cube data into a single array to allow for a single histogram.
        # Otherwise we plot xdim histograms stacked.
        member_data_1d = (member.data).flatten()
        plt.hist(member_data_1d, density=True, stacked=True)
        axes = plt.gca()
        mtitle = _set_postage_stamp_title(member.coord(stamp_coordinate))
        axes.set_title(f"{mtitle}")
        axes.set_xlim(vmin, vmax)

    # Overall figure title.
    fig.suptitle(title, fontsize=16)

    # Save plot.
    _save_close_figure(fig, "histogram postage stamp", filename)


def _plot_and_save_postage_stamps_in_single_plot_histogram_series(
    cube: iris.cube.Cube,
    filename: str,
    title: str,
    stamp_coordinate: str,
    vmin: float,
    vmax: float,
    **kwargs,
):
    fig, ax = plt.subplots(figsize=(10, 10), facecolor="w", edgecolor="k")
    ax.set_title(title, fontsize=16)
    ax.set_xlim(vmin, vmax)
    ax.set_xlabel(f"{cube.name()} / {cube.units}", fontsize=14)
    ax.set_ylabel("normalised probability density", fontsize=14)
    # Loop over all slices along the stamp_coordinate
    for member in cube.slices_over(stamp_coordinate):
        # Flatten the member data to 1D
        member_data_1d = member.data.flatten()
        # Plot the histogram using plt.hist
        mtitle = _set_postage_stamp_title(member.coord(stamp_coordinate))
        plt.hist(
            member_data_1d,
            density=True,
            stacked=True,
            label=f"{mtitle}",
        )

    # Add a legend
    ax.legend(fontsize=16)

    # Save plot.
    _save_close_figure(fig, "histogram postage stamp", filename)
