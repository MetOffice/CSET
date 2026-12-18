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

import itertools
import logging
import math
from typing import Literal

import iris
import iris.coords
import iris.cube
import iris.exceptions
import iris.plot as iplt
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from iris.cube import CubeList

from CSET._common import (
    get_recipe_metadata,
    iter_maybe,
    slugify,
)
from CSET.operators._utils import (
    check_stamp_coordinate,
    get_num_models,
    validate_cube_shape,
    validate_cubes_coords,
)
from CSET.operators.plot._colormaps import (
    colorbar_map_levels,
    get_model_colors_map,
)
from CSET.operators.plot._common import (
    _append_to_plot_index,
    _find_matched_slices,
    _make_plot_html_page,
    _save_close_figure,
    _select_series_coord,
    _set_title_and_filename,
)

logger = logging.getLogger(__name__)

# Use a non-interactive plotting backend.
mpl.use("agg")


# TODO: Expand function to handle ensemble data.
# line_coordinate: str, optional
#     Coordinate about which to plot multiple lines. Defaults to
#     ``"realization"``.
def plot_line_series(
    cube: iris.cube.Cube | iris.cube.CubeList,
    filename: str | None = None,
    series_coordinate: str = "time",
    sequence_coordinate: str = "time",
    # add the following for ensembles
    stamp_coordinate: str = "realization",
    single_plot: bool = False,
    **kwargs,
) -> iris.cube.Cube | iris.cube.CubeList:
    """Plot a line plot for the specified coordinate.

    The Cube or CubeList must be 1D.

    Parameters
    ----------
    iris.cube | iris.cube.CubeList
        Cube or CubeList of the data to plot. The individual cubes should have a single dimension.
        The cubes should cover the same phenomenon i.e. all cubes contain temperature data.
        We do not support different data such as temperature and humidity in the same CubeList for plotting.
    filename: str, optional
        Name of the plot to write, used as a prefix for plot sequences. Defaults
        to the recipe name.
    series_coordinate: str, optional
        Coordinate about which to make a series. Defaults to ``"time"``. This
        coordinate must exist in the cube.

    Returns
    -------
    iris.cube.Cube | iris.cube.CubeList
        The original Cube or CubeList (so further operations can be applied).

    Raises
    ------
    ValueError
        If the cubes don't have the right dimensions.
    TypeError
        If the cube isn't a Cube or CubeList.
    """
    # Ensure we have a name for the plot file.
    recipe_title = get_recipe_metadata().get("title", iter_maybe(cube)[0].name())

    num_models = get_num_models(cube)

    validate_cube_shape(cube, num_models)

    # Iterate over all cubes and extract coordinate to plot.
    cubes = iris.cube.CubeList(iter_maybe(cube))

    coords = []
    for model_cube in cubes:
        try:
            coords.append(model_cube.coord(series_coordinate))
        except iris.exceptions.CoordinateNotFoundError as err:
            raise ValueError(
                f"Cube must have a {series_coordinate} coordinate."
            ) from err
        # Count cube dimensions and exclude realization and
        # forecast_reference_time if they exist.
        ndim = model_cube.ndim

        # Check if there is a valid stamp coordinate in cube dimensions.
        if stamp_coordinate == "realization":
            stamp_coordinate = check_stamp_coordinate(model_cube)

        if model_cube.coords(stamp_coordinate):
            # returns coord dimension
            realization_dims = model_cube.coord_dims(stamp_coordinate)

            # Only subtract if realization is a dimension coordinate
            if realization_dims:
                ndim -= len(realization_dims)

        if model_cube.coords("forecast_reference_time"):
            frt_dims = model_cube.coord_dims("forecast_reference_time")

            # Only subtract if frt is a dimension coordinate
            if frt_dims:
                ndim -= len(frt_dims)

        if ndim > 2:
            raise ValueError(
                "Cube must be 1D or 2D (excluding any realization or forecast_reference_time dimensions)."
            )

    plot_index = []

    # Check if this is a spectral plot by looking for spectral coordinates
    is_spectral_plot = series_coordinate in [
        "frequency",
        "physical_wavenumber",
        "wavelength",
    ]

    if is_spectral_plot:
        # If series coordinate is frequency, physical_wavenumber or wavelength, for example power spectra with series
        # coordinate frequency/wavenumber.
        # If several power spectra are plotted with time as sequence_coordinate for the
        # time slider option.

        # Internal plotting function.
        plotting_func = _plot_and_save_line_power_spectrum_series

        for model_cube in cubes:
            # check for sequence_coordinate, default to time if only available
            coord_names = (sequence_coordinate, "time")
            if not any(model_cube.coords(name) for name in coord_names):
                raise ValueError(f"Cube must have a {sequence_coordinate} coordinate.")
            if not model_cube.coords(sequence_coordinate):
                sequence_coordinate = "time"

        if num_models == 1:
            # check for ensembles
            if (
                stamp_coordinate in [c.name() for c in cubes[0].coords()]
                and cubes[0].coord(stamp_coordinate).shape[0] > 1
            ):
                if single_plot:
                    # Plot spectra, mean and ensemble spread on 1 plot
                    plotting_func = _plot_and_save_postage_stamps_in_single_plot_power_spectrum_series
                else:
                    # Plot postage stamps
                    plotting_func = _plot_and_save_postage_stamp_power_spectrum_series
            cube_iterables = cubes[0].slices_over(sequence_coordinate)
            nplot = np.size(cubes[0].coord(sequence_coordinate).points)
        else:
            all_points = sorted(
                set(
                    itertools.chain.from_iterable(
                        cb.coord(sequence_coordinate).points for cb in cubes
                    )
                )
            )
            all_slices = list(
                itertools.chain.from_iterable(
                    cb.slices_over(sequence_coordinate) for cb in cubes
                )
            )
            # Matched slices (matched by seq coord point; it may happen that
            # evaluated models do not cover the same seq coord range, hence matching
            # necessary)
            cube_iterables = [
                iris.cube.CubeList(
                    s
                    for s in all_slices
                    if s.coord(sequence_coordinate).points[0] == point
                )
                for point in all_points
            ]
            nplot = len(all_points)

        # Create a plot for each value of the sequence coordinate. Allowing for
        # multiple cubes in a CubeList to be plotted in the same plot for similar
        # sequence values. Passing a CubeList into the internal plotting function
        # for similar values of the sequence coordinate. cube_slice can be an
        # iris.cube.Cube or an iris.cube.CubeList.

        for cube_slice in cube_iterables:
            # Normalize cube_slice to a list of cubes
            if isinstance(cube_slice, iris.cube.CubeList):
                cubes = list(cube_slice)
            elif isinstance(cube_slice, iris.cube.Cube):
                cubes = [cube_slice]
            else:
                raise TypeError(f"Expected Cube or CubeList, got {type(cube_slice)}")

            # Use sequence value so multiple sequences can merge.
            seq_coord = cube_slice[0].coord(sequence_coordinate)
            plot_title, plot_filename = _set_title_and_filename(
                seq_coord, nplot, recipe_title, filename
            )

            # Format the coordinate value in a unit appropriate way.
            title = f"{recipe_title}\n [{seq_coord.units.title(seq_coord.points[0])}]"

            # Use sequence (e.g. time) bounds if plotting single non-sequence outputs
            if nplot == 1 and seq_coord.has_bounds and np.size(seq_coord.bounds) > 1:
                title = f"{recipe_title}\n [{seq_coord.units.title(seq_coord.bounds[0][0])} to {seq_coord.units.title(seq_coord.bounds[0][1])}]"

            # Do the actual plotting.
            plotting_func(
                cube_slice,
                coords,
                stamp_coordinate,
                plot_filename,
                title,
                series_coordinate,
            )

            plot_index.append(plot_filename)
    else:
        # Format the title and filename using plotted series coordinate
        nplot = 1
        seq_coord = coords[0]
        plot_title, plot_filename = _set_title_and_filename(
            seq_coord, nplot, recipe_title, filename
        )

        # Treat cubes with station coordinate as point observation timeseries, looping over available points
        if (
            "station" in [c.name() for c in cubes[0].coords()]
            and len(cubes[0].coord("station").points) > 1
        ):
            for station in cubes[0].coord("station").points:
                station_cubes = cubes.extract(iris.Constraint(station=station))
                station_name = station_cubes[0].coord("Station_Name").points[0]
                station_plotname = plot_filename.replace(
                    ".png", "_" + station_name + ".png"
                )
                _plot_and_save_line_series(
                    station_cubes,
                    coords,
                    "realization",
                    station_plotname,
                    f"{plot_title} {station_name}",
                )
                plot_index.append(station_plotname)

        else:
            # Do the actual plotting for all other series coordinate options.
            _plot_and_save_line_series(
                cubes, coords, stamp_coordinate, plot_filename, plot_title
            )

            plot_index.append(plot_filename)

    # append plot to list of plots
    complete_plot_index = _append_to_plot_index(plot_index)

    # Make a page to display the plots.
    _make_plot_html_page(complete_plot_index)

    return cube


def plot_vertical_line_series(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    filename: str | None = None,
    series_coordinate: str = "model_level_number",
    sequence_coordinate: str = "time",
    # line_coordinate: str = "realization",
    **kwargs,
) -> iris.cube.Cube | iris.cube.CubeList:
    """Plot a line plot against a type of vertical coordinate.

    The Cube or CubeList must be 1D.

    A 1D line plot with y-axis as pressure coordinate can be plotted, but if the sequence_coordinate is present
    then a sequence of plots will be produced.

    Parameters
    ----------
    iris.cube | iris.cube.CubeList
        Cube or CubeList of the data to plot. The individual cubes should have a single dimension.
        The cubes should cover the same phenomenon i.e. all cubes contain temperature data.
        We do not support different data such as temperature and humidity in the same CubeList for plotting.
    filename: str, optional
        Name of the plot to write, used as a prefix for plot sequences. Defaults
        to the recipe name.
    series_coordinate: str, optional
        Coordinate to plot on the y-axis. Can be ``pressure`` or
        ``model_level_number`` for UM, or ``full_levels`` or ``half_levels``
        for LFRic. Defaults to ``model_level_number``.
        This coordinate must exist in the cube.
    sequence_coordinate: str, optional
        Coordinate about which to make a plot sequence. Defaults to ``"time"``.
        This coordinate must exist in the cube.

    Returns
    -------
    iris.cube.Cube | iris.cube.CubeList
        The original Cube or CubeList (so further operations can be applied).
        Plotted data.

    Raises
    ------
    ValueError
        If the cubes doesn't have the right dimensions.
    TypeError
        If the cube isn't a Cube or CubeList.
    """
    # Ensure we have a name for the plot file.
    recipe_title = get_recipe_metadata().get("title", iter_maybe(cubes)[0].name())

    cubes = iter_maybe(cubes)
    # Initialise empty list to hold all data from all cubes in a CubeList
    all_data = []

    # Store min/max ranges for x range.
    x_levels = []

    num_models = get_num_models(cubes)

    validate_cube_shape(cubes, num_models)

    # Iterate over all cubes in cube or CubeList and plot.
    coords = []
    for cube in cubes:
        # Test if series coordinate i.e. pressure level exist for any cube with cube.ndim >=1.
        try:
            coords.append(cube.coord(series_coordinate))
        except iris.exceptions.CoordinateNotFoundError as err:
            raise ValueError(
                f"Cube must have a {series_coordinate} coordinate."
            ) from err

        try:
            if cube.ndim > 1 or not cube.coords("realization"):
                cube.coord(sequence_coordinate)
        except iris.exceptions.CoordinateNotFoundError as err:
            raise ValueError(
                f"Cube must have a {sequence_coordinate} coordinate or be 1D, or 2D with a realization coordinate."
            ) from err

        # Get minimum and maximum from levels information.
        _, levels, _ = colorbar_map_levels(cube, axis="x")
        if levels is not None:
            x_levels.append(min(levels))
            x_levels.append(max(levels))
        else:
            all_data.append(cube.data)

    if len(x_levels) == 0:
        # Combine all data into a single NumPy array
        combined_data = np.concatenate(all_data)

        # Set the lower and upper limit for the x-axis to ensure all plots have
        # same range. This needs to read the whole cube over the range of the
        # sequence and if applicable postage stamp coordinate.
        vmin = np.floor(combined_data.min())
        vmax = np.ceil(combined_data.max())
    else:
        vmin = min(x_levels)
        vmax = max(x_levels)

    # Check if the cube has a sequence coordinate (e.g. time). If not, plot
    # a single profile directly without iterating over a sequence.
    sequence_coords = [
        cube.coord(sequence_coordinate)
        for cube in cubes
        if cube.coords(sequence_coordinate)
    ]
    has_sequence_coord = len(sequence_coords) == len(cubes) and all(
        np.size(coord.points) > 1 for coord in sequence_coords
    )
    has_scalar_sequence_coord = len(sequence_coords) == len(cubes) and all(
        np.size(coord.points) == 1 for coord in sequence_coords
    )

    plot_index = []
    if has_sequence_coord:
        # Matching the slices (matching by seq coord point; it may happen that
        # evaluated models do not cover the same seq coord range, hence matching
        # necessary)
        cube_iterables = _find_matched_slices(cubes, sequence_coordinate)
        nplot = np.size(cubes[0].coord(sequence_coordinate).points)
        for cubes_slice in cube_iterables:
            # Format the coordinate value in a unit appropriate way.
            seq_coord = cubes_slice[0].coord(sequence_coordinate)
            plot_title, plot_filename = _set_title_and_filename(
                seq_coord, nplot, recipe_title, filename
            )

            # Do the actual plotting.
            _plot_and_save_vertical_line_series(
                cubes_slice,
                coords,
                "realization",
                plot_filename,
                series_coordinate,
                title=plot_title,
                vmin=vmin,
                vmax=vmax,
            )
            plot_index.append(plot_filename)
    elif has_scalar_sequence_coord:
        # Scalar sequence coordinate (typically aggregated time bounds):
        # make one plot and include sequence period in title/filename.
        plot_title, plot_filename = _set_title_and_filename(
            sequence_coords[0], 1, recipe_title, filename
        )

        _plot_and_save_vertical_line_series(
            cubes,
            coords,
            "realization",
            plot_filename,
            series_coordinate,
            title=plot_title,
            vmin=vmin,
            vmax=vmax,
        )
        plot_index.append(plot_filename)
    else:
        # 1D case: no sequence coordinate, plot a single profile.
        plot_title = recipe_title
        if filename:
            plot_filename = filename
        else:
            plot_filename = f"{slugify(plot_title)}.png"

        _plot_and_save_vertical_line_series(
            cubes,
            coords,
            "realization",
            plot_filename,
            series_coordinate,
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


def plot_line_series_with_error_bars(
    cubes: tuple[CubeList, CubeList, CubeList, CubeList],
    filename: str | None = None,
    series_coordinate: str = "time",
    **kwargs,
) -> CubeList:
    """Plot a line series of the mean with error bars from an interval.

    Plots one line per model against ``series_coordinate``, using the mean
    cubes, with error bars spanning the lower to upper interval values.

    Parameters
    ----------
    cubes: tuple[iris.cube.CubeList, iris.cube.CubeList, iris.cube.CubeList, iris.cube.CubeList]
        Four CubeLists, in the order ``(significance, lower interval, upper
        interval, mean)``, each with one cube per model. The significance cubes
        are not plotted here.
    filename: str, optional
        Name of the plot to write, used as a prefix for plot sequences. Defaults
        to the recipe name.
    series_coordinate: str, optional
        Coordinate to plot along the x-axis. Defaults to ``"time"``. This
        coordinate must exist in every mean cube.

    Returns
    -------
    iris.cube.CubeList
        The mean cubes (so further operations can be applied).

    Raises
    ------
    ValueError
        If a mean cube doesn't have ``series_coordinate``, has more than 2
        dimensions, or if the number of cubes in the mean, lower or upper
        interval CubeList doesn't match the number of models
    """
    sig_cubes, lowerint_cubes, upperint_cubes, mean_cubes = cubes
    # Ensure we have a name for the plot file.
    recipe_title = get_recipe_metadata().get("title", mean_cubes[0].name())

    num_models = get_num_models(mean_cubes)

    validate_cube_shape(mean_cubes, num_models)
    validate_cube_shape(upperint_cubes, num_models)
    validate_cube_shape(lowerint_cubes, num_models)

    # Iterate over all cubes and extract coordinate to plot.
    cubes = iris.cube.CubeList(iter_maybe(mean_cubes))

    coords = []
    for model_cube in cubes:
        try:
            coords.append(model_cube.coord(series_coordinate))
        except iris.exceptions.CoordinateNotFoundError as err:
            raise ValueError(
                f"Cube must have a {series_coordinate} coordinate."
            ) from err
        # Count cube dimensions and exclude realization and
        # forecast_reference_time if they exist.
        ndim = model_cube.ndim

        if ndim > 2:
            raise ValueError(
                "Cube must be 1D or 2D (excluding any realization or forecast_reference_time dimensions)."
            )

    nplot = 1
    seq_coord = coords[0]
    plot_title, plot_filename = _set_title_and_filename(
        seq_coord, nplot, recipe_title, filename
    )

    int_cubes = (lowerint_cubes, upperint_cubes)
    _plot_and_save_line_series(
        cubes, coords, "realization", plot_filename, plot_title, int_cubes=int_cubes
    )

    # append plot to list of plots
    complete_plot_index = _append_to_plot_index([plot_filename])

    # Make a page to display the plots.
    _make_plot_html_page(complete_plot_index)

    return cubes


def _plot_and_save_line_series(
    cubes: iris.cube.CubeList,
    coords: list[iris.coords.Coord],
    ensemble_coord: str | None,
    filename: str,
    title: str,
    err_style: Literal["band", "errorbar"] = "errorbar",
    **kwargs,
):
    """Plot and save a 1D line series.

    Parameters
    ----------
    cubes: Cube or CubeList
        Cube or CubeList containing the cubes to plot on the y-axis.
    coords: list[Coord]
        Coordinates to plot on the x-axis, one per cube.
    ensemble_coord: str
        Ensemble coordinate in the cube.
    filename: str
        Filename of the plot to write.
    title: str
        Plot title.
    """
    int_cubes = kwargs.get("int_cubes", False)
    fig = plt.figure(figsize=(10, 10), facecolor="w", edgecolor="k")

    model_colors_map = get_model_colors_map(cubes)

    # Store min/max ranges.
    y_levels = []

    # Check match-up across sequence coords gives consistent sizes
    validate_cubes_coords(cubes, coords)

    for cube, coord in zip(cubes, coords, strict=True):
        label = None
        color = "black"
        if model_colors_map:
            label = cube.attributes.get("model_name")
            color = model_colors_map.get(label)

        if not cube.coords(ensemble_coord):
            lower_cubes, upper_cubes = int_cubes
            constraint = iris.AttributeConstraint(
                model_name=cube.attributes.get("model_name")
            )
            lower = lower_cubes.extract_cube(constraint).data
            upper = upper_cubes.extract_cube(constraint).data

            if err_style == "band":
                plt.fill_between(
                    coord.points,
                    lower,
                    upper,
                    color=color,
                    alpha=0.2,
                    lw=0,
                )
            elif err_style == "errorbar":
                central = cube.data
                yerr = np.ma.vstack([central - lower, upper - central])
                plt.errorbar(
                    coord.points,
                    central,
                    yerr=yerr,
                    fmt="none",  # don't redraw the line/markers
                    ecolor=color,
                    elinewidth=1,
                    capsize=3,
                    alpha=0.7,
                )
            else:
                raise ValueError(
                    f"ci_style must be 'band' or 'errorbar', got {err_style!r}"
                )
        else:
            for cube_slice in cube.slices_over(ensemble_coord):
                # Label with (control) if part of an ensemble or not otherwise.
                if cube_slice.coord(ensemble_coord).points == [0]:
                    iplt.plot(
                        coord,
                        cube_slice,
                        color=color,
                        marker="o",
                        ls="-",
                        lw=3,
                        label=f"{label} (control)"
                        if len(cube.coord(ensemble_coord).points) > 1
                        else label,
                    )
                    # Label with (perturbed) if part of an ensemble and not the control.
                else:
                    iplt.plot(
                        coord,
                        cube_slice,
                        color=color,
                        ls="-",
                        lw=1.5,
                        alpha=0.75,
                        label=f"{label} (member)",
                    )

        # Calculate the global min/max if multiple cubes are given.
        _, levels, _ = colorbar_map_levels(cube, axis="y")
        if levels is not None:
            y_levels.append(min(levels))
            y_levels.append(max(levels))

    # Get the current axes.
    ax = plt.gca()

    # Add some labels and tweak the style.
    # check if cubes[0] works for single cube if not CubeList
    if coords[0].name() == "time":
        ax.set_xlabel(f"{coords[0].name()}", fontsize=14)
    else:
        ax.set_xlabel(f"{coords[0].name()} / {coords[0].units}", fontsize=14)
    ax.set_ylabel(f"{cubes[0].name()} / {cubes[0].units}", fontsize=14)
    ax.set_title(title, fontsize=16)

    ax.ticklabel_format(axis="y", useOffset=False)
    ax.tick_params(axis="x", labelrotation=15)
    ax.tick_params(axis="both", labelsize=12)

    # Set y limits to global min and max, autoscale if colorbar doesn't exist.
    if y_levels:
        ax.set_ylim(min(y_levels), max(y_levels))
        logger.debug("Line plot with y-axis limits %s-%s", min(y_levels), max(y_levels))
    else:
        ax.autoscale()

    # Add gridlines
    ax.grid(linestyle="--", color="grey", linewidth=1)
    # Add zero line
    ymin, ymax = ax.get_ylim()
    if ymin < 0.0 and ymax > 0.0:
        ax.axhline(y=0, xmin=0, xmax=1, ls="-", color="grey", lw=2)
    # Identify unique labels for legend
    handles = list(
        {
            label: handle
            for (handle, label) in zip(*ax.get_legend_handles_labels(), strict=True)
        }.values()
    )
    ax.legend(handles=handles, loc="best", ncol=1, frameon=True, fontsize=16)

    # Save plot.
    _save_close_figure(fig, "line", filename)


def _plot_and_save_line_power_spectrum_series(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    coords: list[iris.coords.Coord],
    ensemble_coord: str,
    filename: str,
    title: str,
    series_coordinate: str,
    **kwargs,
):
    """Plot and save a 1D line series.

    Parameters
    ----------
    cubes: Cube or CubeList
        Cube or CubeList containing the cubes to plot on the y-axis.
    coords: list[Coord]
        Coordinates to plot on the x-axis, one per cube.
    ensemble_coord: str
        Ensemble coordinate in the cube.
    filename: str
        Filename of the plot to write.
    title: str
        Plot title.
    series_coordinate: str
        Coordinate being plotted on x-axis. In case of spectra frequency, physical_wavenumber, or wavelength.
    """
    fig = plt.figure(figsize=(10, 10), facecolor="w", edgecolor="k")
    model_colors_map = get_model_colors_map(cubes)
    ax = plt.gca()

    # Store min/max ranges.
    y_levels = []

    line_marker = None
    line_width = 1

    for cube in iter_maybe(cubes):
        # next 2 lines replace chunk of code.
        xcoord = _select_series_coord(cube, series_coordinate)
        xname = xcoord.points

        label = None
        color = "black"
        if model_colors_map:
            label = cube.attributes.get("model_name")
            color = model_colors_map.get(label)
        for cube_slice in cube.slices_over(ensemble_coord):
            yfield = cube_slice.data  # power spectrum

            # If data from power spectra is all np.nans (like T+0h rainfall field which
            # might be full of zeros), then set yfield to zeros so it doesn't crash the
            # plotting.
            if np.all(np.isnan(yfield)):
                yfield = np.zeros_like(yfield)

            # Label with (control) if part of an ensemble or not otherwise.
            if cube_slice.coord(ensemble_coord).points == [0]:
                ax.plot(
                    xname,
                    yfield,
                    color=color,
                    marker=line_marker,
                    ls="-",
                    lw=line_width,
                    label=f"{label} (control)"
                    if len(cube.coord(ensemble_coord).points) > 1
                    else label,
                )
                # Label with (perturbed) if part of an ensemble and not the control.
            else:
                ax.plot(
                    xname,
                    yfield,
                    color=color,
                    ls="-",
                    lw=1.5,
                    alpha=0.75,
                    label=f"{label} (member)",
                )

        # Calculate the global min/max if multiple cubes are given.
        _, levels, _ = colorbar_map_levels(cube, axis="y")
        if levels is not None:
            y_levels.append(min(levels))
            y_levels.append(max(levels))

    # Add some labels and tweak the style.

    title = f"{title}"
    ax.set_title(title, fontsize=16)

    # Set appropriate x-axis label based on coordinate
    if series_coordinate == "wavelength" or (
        hasattr(xcoord, "long_name") and xcoord.long_name == "wavelength"
    ):
        ax.set_xlabel("Wavelength (km)", fontsize=14)
    elif series_coordinate == "physical_wavenumber" or (
        hasattr(xcoord, "long_name") and xcoord.long_name == "physical_wavenumber"
    ):
        ax.set_xlabel("Wavenumber (km⁻¹)", fontsize=14)
    else:  # frequency or check units
        if hasattr(xcoord, "units") and str(xcoord.units) == "km-1":
            ax.set_xlabel("Wavenumber (km⁻¹)", fontsize=14)
        else:
            ax.set_xlabel("Wavenumber", fontsize=14)

    ax.set_ylabel("Power Spectral Density", fontsize=14)
    ax.tick_params(axis="both", labelsize=12)

    # Set y limits to global min and max, autoscale if colorbar doesn't exist.

    # Set log-log scale
    ax.set_xscale("log")
    ax.set_yscale("log")

    # Add gridlines
    ax.grid(linestyle="--", color="grey", linewidth=1)
    # Ientify unique labels for legend
    handles = list(
        {
            label: handle
            for (handle, label) in zip(*ax.get_legend_handles_labels(), strict=True)
        }.values()
    )
    ax.legend(handles=handles, loc="best", ncol=1, frameon=True, fontsize=16)

    # Save plot.
    _save_close_figure(fig, "line power spectrum", filename)


def _plot_and_save_vertical_line_series(
    cubes: iris.cube.CubeList,
    coords: list[iris.coords.Coord],
    ensemble_coord: str,
    filename: str,
    series_coordinate: str,
    title: str,
    vmin: float,
    vmax: float,
    **kwargs,
):
    """Plot and save a 1D line series in vertical.

    Parameters
    ----------
    cubes: CubeList
        1 dimensional Cube or CubeList of the data to plot on x-axis.
    coord: list[Coord]
        Coordinates to plot on the y-axis, one per cube.
    ensemble_coord: str
        Ensemble coordinate in the cube.
    filename: str
        Filename of the plot to write.
    series_coordinate: str
        Coordinate to use as vertical axis.
    title: str
        Plot title.
    vmin: float
        Minimum value for the x-axis.
    vmax: float
        Maximum value for the x-axis.
    """
    # plot the vertical pressure axis using log scale
    fig = plt.figure(figsize=(10, 10), facecolor="w", edgecolor="k")

    model_colors_map = get_model_colors_map(cubes)

    # Check match-up across sequence coords gives consistent sizes
    validate_cubes_coords(cubes, coords)

    for cube, coord in zip(cubes, coords, strict=True):
        label = None
        color = "black"
        if model_colors_map:
            label = cube.attributes.get("model_name")
            color = model_colors_map.get(label)

        for cube_slice in cube.slices_over(ensemble_coord):
            # If ensemble data given plot control member with (control)
            # unless single forecast.
            if cube_slice.coord(ensemble_coord).points == [0]:
                iplt.plot(
                    cube_slice,
                    coord,
                    color=color,
                    marker="o",
                    ls="-",
                    lw=3,
                    label=f"{label} (control)"
                    if len(cube.coord(ensemble_coord).points) > 1
                    else label,
                )
            # If ensemble data given plot perturbed members with (perturbed).
            else:
                iplt.plot(
                    cube_slice,
                    coord,
                    color=color,
                    ls="-",
                    lw=1.5,
                    alpha=0.75,
                    label=f"{label} (member)",
                )

    # Get the current axis
    ax = plt.gca()

    # Special handling for pressure level data.
    if series_coordinate == "pressure":
        # Invert y-axis and set to log scale.
        ax.invert_yaxis()
        ax.set_yscale("log")

        # Define y-ticks and labels for pressure log axis.
        y_tick_labels = [
            "1000",
            "850",
            "700",
            "500",
            "300",
            "200",
            "100",
        ]
        y_ticks = [1000, 850, 700, 500, 300, 200, 100]

        # Set y-axis limits and ticks.
        ax.set_ylim(1100, 100)

    # Test if series_coordinate is model level data. The UM data uses
    # model_level_number and lfric uses full_levels as coordinate.
    elif series_coordinate in ("model_level_number", "full_levels", "half_levels"):
        # Define y-ticks and labels for vertical axis.
        y_ticks = iter_maybe(cubes)[0].coord(series_coordinate).points
        y_tick_labels = [str(int(i)) for i in y_ticks]
        ax.set_ylim(min(y_ticks), max(y_ticks))

    ax.set_yticks(y_ticks)
    ax.set_yticklabels(y_tick_labels)

    # Set x-axis limits.
    ax.set_xlim(vmin, vmax)
    # Mark y=0 if present in plot.
    if vmin < 0.0 and vmax > 0.0:
        ax.axvline(x=0, ymin=0, ymax=1, ls="-", color="grey", lw=2)

    # Add some labels and tweak the style.
    ax.set_ylabel(f"{coord.name()} / {coord.units}", fontsize=14)
    ax.set_xlabel(
        f"{iter_maybe(cubes)[0].name()} / {iter_maybe(cubes)[0].units}", fontsize=14
    )
    ax.set_title(title, fontsize=16)
    ax.ticklabel_format(axis="x")
    ax.tick_params(axis="y")
    ax.tick_params(axis="both", labelsize=12)

    # Add gridlines
    ax.grid(linestyle="--", color="grey", linewidth=1)
    # Ientify unique labels for legend
    handles = list(
        {
            label: handle
            for (handle, label) in zip(*ax.get_legend_handles_labels(), strict=True)
        }.values()
    )
    ax.legend(handles=handles, loc="best", ncol=1, frameon=True, fontsize=16)

    # Save plot.
    _save_close_figure(fig, "vertical line", filename)


def _plot_and_save_postage_stamp_power_spectrum_series(
    cubes: iris.cube.Cube,
    coords: list[iris.coords.Coord],
    stamp_coordinate: str,
    filename: str,
    title: str,
    series_coordinate: str | None = None,
    **kwargs,
):
    """Plot and save postage (ensemble members) stamps for a power spectrum series.

    Parameters
    ----------
    cubes: Cube or CubeList
        Cube or Cubelist of the power spectrum data.
    coords: list[Coord]
        Coordinates to plot on the x-axis, one per cube.
    stamp_coordinate: str
        Coordinate that becomes different plots.
    filename: str
        Filename of the plot to write.
    title: str
        Plot title.
    series_coordinate: str, optional
        Coordinate being plotted on x-axis. In case of spectra frequency, physical_wavenumber, or wavelength.

    """
    # Use the smallest square grid that will fit the members.
    grid_size = math.ceil(math.sqrt(len(cubes.coord(stamp_coordinate).points)))

    fig = plt.figure(figsize=(10, 10), facecolor="w", edgecolor="k")
    model_colors_map = get_model_colors_map(cubes)
    # ax = plt.gca()
    # Make a subplot for each member.
    for member, subplot in zip(
        cubes.slices_over(stamp_coordinate), range(1, grid_size**2 + 1), strict=False
    ):
        ax = plt.subplot(grid_size, grid_size, subplot)

        # Store min/max ranges.
        y_levels = []

        line_marker = None
        line_width = 1

        for cube in iter_maybe(member):
            xcoord = _select_series_coord(cube, series_coordinate)
            xname = xcoord.points

            yfield = cube.data  # power spectrum
            label = None
            color = "black"
            if model_colors_map:
                label = cube.attributes.get("model_name")
                color = model_colors_map.get(label)

            if member.coord(stamp_coordinate).points == [0]:
                ax.plot(
                    xname,
                    yfield,
                    color=color,
                    marker=line_marker,
                    ls="-",
                    lw=line_width,
                    label=f"{label} (control)"
                    if len(cube.coord(stamp_coordinate).points) > 1
                    else label,
                )
                # Label with member if part of an ensemble and not the control.
            else:
                ax.plot(
                    xname,
                    yfield,
                    color=color,
                    ls="-",
                    lw=1.5,
                    alpha=0.75,
                    label=f"{label} (member)",
                )

            # Calculate the global min/max if multiple cubes are given.
            _, levels, _ = colorbar_map_levels(cube, axis="y")
            if levels is not None:
                y_levels.append(min(levels))
                y_levels.append(max(levels))

        # Add some labels and tweak the style.
        title = f"{title}"
        ax.set_title(title, fontsize=16)

        # Set appropriate x-axis label based on coordinate
        if series_coordinate == "wavelength" or (
            hasattr(xcoord, "long_name") and xcoord.long_name == "wavelength"
        ):
            ax.set_xlabel("Wavelength (km)", fontsize=14)
        elif series_coordinate == "physical_wavenumber" or (
            hasattr(xcoord, "long_name") and xcoord.long_name == "physical_wavenumber"
        ):
            ax.set_xlabel("Wavenumber (km⁻¹)", fontsize=14)
        else:  # frequency or check units
            if hasattr(xcoord, "units") and str(xcoord.units) == "km-1":
                ax.set_xlabel("Wavenumber (km⁻¹)", fontsize=14)
            else:
                ax.set_xlabel("Wavenumber", fontsize=14)

        ax.set_ylabel("Power Spectral Density", fontsize=14)
        ax.tick_params(axis="both", labelsize=12)

        # Set log-log scale
        ax.set_xscale("log")
        ax.set_yscale("log")

        # Add gridlines
        ax.grid(linestyle="--", color="grey", linewidth=1)
        # Ientify unique labels for legend
        handles = list(
            {
                label: handle
                for (handle, label) in zip(*ax.get_legend_handles_labels(), strict=True)
            }.values()
        )
        ax.legend(handles=handles, loc="best", ncol=1, frameon=True, fontsize=16)

        ax = plt.gca()
        ax.set_title(f"Member #{member.coord(stamp_coordinate).points[0]}")

    # Save plot.
    _save_close_figure(fig, "histogram postage stamp", filename)


def _plot_and_save_postage_stamps_in_single_plot_power_spectrum_series(
    cubes: iris.cube.Cube,
    coords: list[iris.coords.Coord],
    stamp_coordinate: str,
    filename: str,
    title: str,
    series_coordinate: str | None = None,
    **kwargs,
):
    """Plot and save power spectra for ensemble members in single plot.

    Parameters
    ----------
    cubes: Cube or CubeList
        Cube or Cubelist of the power spectrum data.
    coords: list[Coord]
        Coordinates to plot on the x-axis, one per cube.
    stamp_coordinate: str
        Coordinate that becomes different plots.
    filename: str
        Filename of the plot to write.
    title: str
        Plot title.
    series_coordinate: str, optional
        Coordinate being plotted on x-axis. In case of spectra frequency, physical_wavenumber, or wavelength.

    """
    fig, ax = plt.subplots(figsize=(10, 10), facecolor="w", edgecolor="k")
    model_colors_map = get_model_colors_map(cubes)

    line_marker = None
    line_width = 1

    # Compute ensemble statistics to show spread
    mean_cube = cubes.collapsed(stamp_coordinate, iris.analysis.MEAN)
    min_cube = cubes.collapsed(stamp_coordinate, iris.analysis.MIN)
    max_cube = cubes.collapsed(stamp_coordinate, iris.analysis.MAX)

    xcoord_global = mean_cube.coord(series_coordinate)
    x_global = xcoord_global.points

    for i, member in enumerate(cubes.slices_over(stamp_coordinate)):
        xcoord = _select_series_coord(member, series_coordinate)
        xname = xcoord.points

        yfield = member.data  # power spectrum
        color = "black"
        if model_colors_map:
            label = member.attributes.get("model_name") if i == 0 else None
            color = model_colors_map.get(label)

        if member.coord(stamp_coordinate).points == [0]:
            ax.plot(
                xname,
                yfield,
                color=color,
                marker=line_marker,
                ls="-",
                lw=line_width,
                label=f"{label} (control)"
                if len(member.coord(stamp_coordinate).points) > 1
                else label,
            )
            # Label with member number if part of an ensemble and not the control.
        else:
            ax.plot(
                xname,
                yfield,
                color=color,
                ls="-",
                lw=1.5,
                alpha=0.75,
                label=label,
            )

    # Set appropriate x-axis label based on coordinate
    if series_coordinate == "wavelength" or (
        hasattr(xcoord, "long_name") and xcoord.long_name == "wavelength"
    ):
        ax.set_xlabel("Wavelength (km)", fontsize=14)
    elif series_coordinate == "physical_wavenumber" or (
        hasattr(xcoord, "long_name") and xcoord.long_name == "physical_wavenumber"
    ):
        ax.set_xlabel("Wavenumber (km⁻¹)", fontsize=14)
    else:  # frequency or check units
        if hasattr(xcoord, "units") and str(xcoord.units) == "km-1":
            ax.set_xlabel("Wavenumber (km⁻¹)", fontsize=14)
        else:
            ax.set_xlabel("Wavenumber", fontsize=14)

    # Add ensemble spread shading
    ax.fill_between(
        x_global,
        min_cube.data,
        max_cube.data,
        color="grey",
        alpha=0.3,
        label="Ensemble spread",
    )

    # Add ensemble mean line
    ax.plot(x_global, mean_cube.data, color="black", lw=1, label="Ensemble mean")

    ax.set_ylabel("Power Spectral Density", fontsize=14)
    ax.tick_params(axis="both", labelsize=12)

    # Set y limits to global min and max, autoscale if colorbar doesn't exist.
    # Set log-log scale
    ax.set_xscale("log")
    ax.set_yscale("log")

    # Add gridlines
    ax.grid(linestyle="--", color="grey", linewidth=1)
    # Identify unique labels for legend
    handles = list(
        {
            label: handle
            for (handle, label) in zip(*ax.get_legend_handles_labels(), strict=True)
        }.values()
    )
    ax.legend(handles=handles, loc="best", ncol=1, frameon=True, fontsize=16)

    # Figure title.
    ax.set_title(title, fontsize=16)

    # Save plot.
    _save_close_figure(fig, "power spectra postage stamp", filename)
