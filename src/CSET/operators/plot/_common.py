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

import fcntl
import importlib.resources
import itertools
import json
import logging
import os
import sys
from pathlib import Path

import cartopy.crs as ccrs
import cartopy.feature as cfeature
import iris
import iris.coords
import iris.exceptions
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from markdown_it import MarkdownIt

from CSET._common import (
    filename_slugify,
    get_recipe_metadata,
    render_file,
    slugify,
)
from CSET.operators._utils import (
    get_cube_yxcoordname,
)
from CSET.operators.plot._colormaps import (
    colorbar_map_levels,
)

logger = logging.getLogger(__name__)

# Use a non-interactive plotting backend.
mpl.use("agg")


def in_sphinx_gallery():
    """Test if running plot code in sphinx-gallery context."""
    return "sphinx_gallery" in sys.modules


def _append_to_plot_index(plot_index: list) -> list:
    """Add plots into the plot index, returning the complete plot index."""
    with open("meta.json", "r+t", encoding="UTF-8") as fp:
        fcntl.flock(fp, fcntl.LOCK_EX)
        fp.seek(0)
        meta = json.load(fp)
        complete_plot_index = meta.get("plots", [])
        complete_plot_index = complete_plot_index + plot_index
        meta["plots"] = complete_plot_index
        if os.getenv("CYLC_TASK_CYCLE_POINT") and not bool(
            os.getenv("DO_CASE_AGGREGATION")
        ):
            meta["case_date"] = os.getenv("CYLC_TASK_CYCLE_POINT", "")
        fp.seek(0)
        fp.truncate()
        json.dump(meta, fp, indent=2)
    return complete_plot_index


def _make_plot_html_page(plots: list):
    """Create a HTML page to display a plot image."""
    # Debug check that plots actually contains some strings.
    assert isinstance(plots[0], str)

    # Load HTML template file.
    operator_files = importlib.resources.files()
    template_file = operator_files.joinpath("_plot_page_template.html")

    # Get some metadata.
    meta = get_recipe_metadata()
    title = meta.get("title", "Untitled")
    description = MarkdownIt().render(meta.get("description", "*No description.*"))

    # Prepare template variables.
    variables = {
        "title": title,
        "description": description,
        "initial_plot": plots[0],
        "plots": plots,
        "title_slug": slugify(title),
    }

    # Render template.
    html = render_file(template_file, **variables)

    # Save completed HTML.
    with open("index.html", "wt", encoding="UTF-8") as fp:
        fp.write(html)


def _save_close_figure(figure, plot_type: str, filename: str):
    """Save generated plot figure file and close figure.

    If running documentation gallery generation, avoid saving to file.

    Parameters
    ----------
    figure:
        Matplotlib Figure object holding all plot elements.
    plot_type: str
        String identifier for plot type for logging information.
    filename: str
        Filename for saved figure.
    """
    if not in_sphinx_gallery():
        figure.savefig(filename, bbox_inches="tight", dpi=_get_plot_resolution())
        logger.info("Saved %s plot to:\n %s", plot_type, Path.cwd() / filename)
        plt.close(figure)


def _is_global_longitude_grid(longitudes: np.ndarray) -> bool:
    """Check for a regular 0-360 grid, allowing a repeated endpoint."""
    if longitudes.ndim != 1 or longitudes.size < 3:
        return False
    points = longitudes.astype(float)
    if points.min() < 0 or points.max() > 360:
        return False
    span = abs(points[-1] - points[0])
    intervals = points.size - 1 if np.isclose(span, 360) else points.size
    return np.allclose(
        np.abs(np.diff(points)), 360 / intervals, atol=np.spacing(np.float32(360))
    )


def _setup_spatial_map(
    cube: iris.cube.Cube,
    figure,
    cmap,
    grid_size: tuple[int, int] | None = None,
    subplot: int | None = None,
):
    """Define map projections, extent and add coastlines and borderlines for spatial plots.

    For spatial map plots, a relevant map projection for rotated or non-rotated inputs
    is specified, and map extent defined based on the input data.

    Parameters
    ----------
    cube: Cube
        2 dimensional (lat and lon) Cube of the data to plot.
    figure:
        Matplotlib Figure object holding all plot elements.
    cmap:
        Matplotlib colormap.
    grid_size: (int, int), optional
        Size of grid (rows, cols) for subplots if multiple spatial subplots in figure.
    subplot: int, optional
        Subplot index if multiple spatial subplots in figure.

    Returns
    -------
    axes:
        Matplotlib GeoAxes definition.
    """
    # Identify min/max plot bounds.
    try:
        lat_axis, lon_axis = get_cube_yxcoordname(cube)
        longitudes = cube.coord(lon_axis).points
        xmin = np.nanmin(longitudes)
        xmax = np.nanmax(longitudes)
        ymin = np.nanmin(cube.coord(lat_axis).points)
        ymax = np.nanmax(cube.coord(lat_axis).points)

        # Adjust bounds within +/- 180.0 if x dimension extends beyond half-globe
        # and is defined on 0-360 (if data is already on -180..180 then no need to shift e.g GPM data).
        on_0_to_360 = xmax > 180.0
        spans_half_globe = xmax - xmin > 180
        if on_0_to_360 and spans_half_globe:
            xmin = xmin - 180.0
            xmax = xmax - 180.0
            logger.debug("Adjusting plot bounds to fit global extent.")

        # Consider map projection orientation.
        # Adapting orientation enables plotting across international dateline.
        # Users can adapt the default central_longitude if alternative projections views.
        if xmax > 180.0 or xmin < -180.0:
            central_longitude = 180.0
        else:
            central_longitude = 0.0

        # Define spatial map projection.
        coord_system = cube.coord(lat_axis).coord_system
        if isinstance(coord_system, iris.coord_systems.RotatedGeogCS):
            # Define rotated pole map projection for rotated pole inputs.
            projection = ccrs.RotatedPole(
                pole_longitude=coord_system.grid_north_pole_longitude,
                pole_latitude=coord_system.grid_north_pole_latitude,
                central_rotated_longitude=central_longitude,
            )
            crs = projection
        elif isinstance(coord_system, iris.coord_systems.TransverseMercator):
            # Define Transverse Mercator projection for TM inputs.
            projection = ccrs.TransverseMercator(
                central_longitude=coord_system.longitude_of_central_meridian,
                central_latitude=coord_system.latitude_of_projection_origin,
                false_easting=coord_system.false_easting,
                false_northing=coord_system.false_northing,
                scale_factor=coord_system.scale_factor_at_central_meridian,
            )
            crs = projection
        else:
            crs = ccrs.PlateCarree()
            # Assume polar projection for regional grids encompassing N. Pole
            if ymin > 20.0 and ymax > 80.0:
                projection = ccrs.NorthPolarStereo(central_longitude=0.0)
            elif ymin < -80.0 and ymax < -20.0:
                projection = ccrs.SouthPolarStereo(central_longitude=central_longitude)
            elif (
                isinstance(coord_system, iris.coord_systems.GeogCS)
                and on_0_to_360
                and spans_half_globe
                and _is_global_longitude_grid(longitudes)
            ):
                # Keep global meshes continuous across the dateline. The
                # shifted bounds are already relative to the 180° meridian.
                projection = crs = ccrs.PlateCarree(central_longitude=180.0)
            # Define regular map projection for non-rotated pole inputs.
            # Alternatives might include e.g. for global model outputs:
            #    projection=ccrs.Robinson(central_longitude=X.y, globe=None)
            #    projection = ccrs.NearsidePerspective(
            #        central_longitude=180.0,
            #        central_latitude=0,
            #        satellite_height=35785831,
            #    )
            # See also https://scitools.org.uk/cartopy/docs/v0.15/crs/projections.html.
            else:
                projection = ccrs.PlateCarree(central_longitude=central_longitude)

        # Define axes for plot (or subplot) with required map projection.
        if subplot is not None:
            axes = figure.add_subplot(
                grid_size[0], grid_size[1], subplot, projection=projection
            )
        else:
            axes = figure.add_subplot(projection=projection)

        # Add coastlines and borderlines if cube contains x and y map coordinates.
        # Avoid adding lines for specific fixed ancillary spatial plots
        if any(
            name in cube.name() for name in ("land_", "orography", "surface_altitude")
        ):
            pass
        else:
            if cmap.name in ["viridis", "Greys"]:
                coastcol = "magenta"
            else:
                coastcol = "black"
            logger.debug("Plotting coastlines and borderlines in colour %s.", coastcol)
            axes.coastlines(resolution="10m", color=coastcol, alpha=0.8)
            axes.add_feature(cfeature.BORDERS, edgecolor=coastcol, alpha=0.3)

        # Add gridlines.
        gl = axes.gridlines(
            alpha=0.3,
            draw_labels=True,
            dms=False,
            x_inline=False,
            y_inline=False,
        )
        gl.top_labels = False
        gl.right_labels = False
        if subplot:
            gl.bottom_labels = False
            gl.left_labels = False
            if subplot % grid_size[1] == 1:
                gl.left_labels = True
            if subplot > ((grid_size[0] - 1) * grid_size[1]):
                gl.bottom_labels = True

        # If is lat/lon spatial map, fix extent to keep plot tight.
        # Specifying crs within set_extent helps ensure only data region is shown.
        if isinstance(
            coord_system, (iris.coord_systems.GeogCS, iris.coord_systems.RotatedGeogCS)
        ):
            axes.set_extent([xmin, xmax, ymin, ymax], crs=crs)

    except ValueError:
        # Skip if not both x and y map coordinates.
        axes = figure.gca()

    return axes


def _get_plot_resolution() -> int:
    """Get resolution of rasterised plots in pixels per inch."""
    return get_recipe_metadata().get("plot_resolution", 100)


def _get_start_end_strings(seq_coord: iris.coords.Coord, use_bounds: bool):
    """Return title and filename based on start and end points or bounds."""
    if use_bounds and seq_coord.has_bounds():
        vals = seq_coord.bounds.flatten()
    else:
        vals = seq_coord.points
    start = seq_coord.units.title(vals[0])
    end = seq_coord.units.title(vals[-1])

    if start == end:
        sequence_title = f"\n [{start}]"
        sequence_fname = f"_{filename_slugify(start)}"
    else:
        sequence_title = f"\n [{start} to {end}]"
        sequence_fname = f"_{filename_slugify(start)}_{filename_slugify(end)}"

    # Do not include time if coord set to zero.
    if (
        seq_coord.units == "hours since 0001-01-01 00:00:00"
        and vals[0] == 0
        and vals[-1] == 0
    ):
        sequence_title = ""
        sequence_fname = ""

    return sequence_title, sequence_fname


def _set_title_and_filename(
    seq_coord: iris.coords.Coord,
    nplot: int,
    recipe_title: str,
    filename: str,
    model_name: str | None = None,
):
    """Set plot title and filename based on cube coordinate.

    Parameters
    ----------
    sequence_coordinate: iris.coords.Coord
        Coordinate about which to make a plot sequence.
    nplot: int
        Number of output plots to generate - controls title/naming.
    recipe_title: str
        Default plot title, potentially to update.
    filename: str
        Input plot filename, potentially to update.

    Returns
    -------
    plot_title: str
        Output formatted plot title string, based on plotted data.
    plot_filename: str
        Output formatted plot filename string.
    """
    ndim = seq_coord.ndim
    npoints = np.size(seq_coord.points)
    sequence_title = ""
    sequence_fname = ""

    # Case 1: Multiple dimension sequence input - list number of aggregated cases
    # (e.g. aggregation histogram plots)
    if ndim > 1:
        ncase = np.shape(seq_coord)[0]
        sequence_title = f"\n [{ncase} cases]"
        sequence_fname = f"_{ncase}cases"

    # Case 2: Single dimension input
    else:
        # Single sequence point
        if npoints == 1:
            if nplot > 1:
                # Default labels for sequence inputs
                sequence_value = seq_coord.units.title(seq_coord.points[0])
                sequence_value = sequence_value.replace(" unknown", "")
                sequence_title = f"\n [{sequence_value}]"
                sequence_fname = f"_{filename_slugify(sequence_value)}"
            else:
                # Aggregated attribute available where input collapsed over aggregation
                try:
                    ncase = seq_coord.attributes["number_reference_times"]
                    sequence_title = f"\n [{ncase} cases]"
                    sequence_fname = f"_{ncase}cases"
                except KeyError:
                    sequence_title, sequence_fname = _get_start_end_strings(
                        seq_coord, use_bounds=seq_coord.has_bounds()
                    )
        # Multiple sequence (e.g. time) points
        else:
            sequence_title, sequence_fname = _get_start_end_strings(
                seq_coord, use_bounds=False
            )

    # Set plot title and filename
    plot_title = f"{recipe_title}{sequence_title}"

    # Set plot filename, defaulting to user input if provided.
    if filename is None:
        filename = slugify(recipe_title)
        plot_filename = f"{filename.rsplit('.', 1)[0]}{sequence_fname}.png"
    else:
        if nplot > 1:
            plot_filename = f"{filename.rsplit('.', 1)[0]}{sequence_fname}.png"
        else:
            plot_filename = f"{filename.rsplit('.', 1)[0]}.png"

    if model_name:
        if "the comparison model" in plot_title:
            plot_title = plot_title.replace("the comparison model", model_name)
            plot_filename = slugify(
                plot_filename.replace("the comparison model", model_name)
            )
        else:
            plot_title = f"{model_name}_{plot_title}"
            plot_filename = slugify(f"{model_name}_{plot_filename}")

    return plot_title, plot_filename


def _select_series_coord(cube, series_coordinate):
    """Determine the grid coordinates to use to calculate grid spacing."""
    spacing_coordinates = ("frequency", "physical_wavenumber", "wavelength")
    if series_coordinate in spacing_coordinates:
        # Try the requested coordinate first then the fallbacks in order.
        fallbacks = [series_coordinate] + [
            c for c in spacing_coordinates if c != series_coordinate
        ]
    else:
        fallbacks = {series_coordinate}

    # Try each possible coordinate.
    for coord in fallbacks:
        try:
            return cube.coord(coord)
        except iris.exceptions.CoordinateNotFoundError:
            logger.debug("Coordinate %s not found.", coord)

    # If we get here, none of the fallback options were found.
    raise iris.exceptions.CoordinateNotFoundError(
        f"No valid coordinate found for '{series_coordinate}' "
        f"or fallback options {fallbacks}"
    )


def _set_postage_stamp_title(stamp_coord: iris.coords.Coord) -> str:
    """Control postage stamp plot output titles based on stamp coordinate."""
    if stamp_coord.name() == "realization":
        mtitle = "Member"
    else:
        mtitle = stamp_coord.name().capitalize()

    if stamp_coord.name() == "time":
        mtitle = f"{stamp_coord.units.title(stamp_coord.points[0])}"
    else:
        mtitle = f"{mtitle} #{stamp_coord.points[0]}"

    return mtitle


def _set_axis_range(cubes):
    """Get minimum and maximum from levels information."""
    levels = None
    for cube in cubes:
        # First check if user-specified "auto" range variable.
        # This maintains the value of levels as None, so proceed.
        _, levels, _ = colorbar_map_levels(cube, axis="y")
        if levels is None:
            break
        # If levels is changed, recheck to use the vmin,vmax or
        # levels-based ranges for histogram plots.
        _, levels, _ = colorbar_map_levels(cube)
        logger.debug("levels: %s", levels)
        if levels is not None:
            vmin = min(levels)
            vmax = max(levels)
            logger.debug("Updated vmin, vmax: %s, %s", vmin, vmax)
            break

    if levels is None:
        vmin = min(np.nanmin(cb.data) for cb in cubes)
        vmax = max(np.nanmax(cb.data) for cb in cubes)

    return vmin, vmax


def _find_matched_slices(cubes, sequence_coordinate):
    """Identify matched cubes in CubeList by sequence_coordinate values.

    Ensures common points are compared for multiple cube inputs.
    """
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
            s for s in all_slices if s.coord(sequence_coordinate).points[0] == point
        )
        for point in all_points
    ]

    return cube_iterables
