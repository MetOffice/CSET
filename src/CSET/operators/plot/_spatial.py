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
from typing import Literal

import cartopy.crs as ccrs
import cartopy.feature as cfeature
import iris
import iris.coords
import iris.cube
import iris.exceptions
import iris.plot as iplt
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from cartopy.mpl.geoaxes import GeoAxes
from mpl_toolkits.axes_grid1.inset_locator import inset_axes

from CSET._common import (
    get_recipe_metadata,
)
from CSET.operators._utils import (
    calc_array_stats,
    check_single_cube,
    check_stamp_coordinate,
    get_cube_yxcoordname,
    is_transect,
    slice_over_maybe,
)
from CSET.operators.plot._colormaps import (
    colorbar_map_levels,
)
from CSET.operators.plot._common import (
    _append_to_plot_index,
    _make_plot_html_page,
    _save_close_figure,
    _set_postage_stamp_title,
    _set_title_and_filename,
    _setup_spatial_map,
)

logger = logging.getLogger(__name__)

# Use a non-interactive plotting backend.
mpl.use("agg")


def spatial_contour_plot(
    cube: iris.cube.Cube,
    filename: str | None = None,
    sequence_coordinate: str = "time",
    stamp_coordinate: str = "realization",
    **kwargs,
) -> iris.cube.Cube:
    """Plot a spatial variable onto a map from a 2D, 3D, or 4D cube.

    A 2D spatial field can be plotted, but if the sequence_coordinate is present
    then a sequence of plots will be produced. Similarly if the stamp_coordinate
    is present then postage stamp plots will be produced.

    Parameters
    ----------
    cube: Cube
        Iris cube of the data to plot. It should have two spatial dimensions,
        such as lat and lon, and may also have a another two dimension to be
        plotted sequentially and/or as postage stamp plots.
    filename: str, optional
        Name of the plot to write, used as a prefix for plot sequences. Defaults
        to the recipe name.
    sequence_coordinate: str, optional
        Coordinate about which to make a plot sequence. Defaults to ``"time"``.
        This coordinate must exist in the cube.
    stamp_coordinate: str, optional
        Coordinate about which to plot postage stamp plots. Defaults to
        ``"realization"``.

    Returns
    -------
    Cube
        The original cube (so further operations can be applied).

    Raises
    ------
    ValueError
        If the cube doesn't have the right dimensions.
    TypeError
        If the cube isn't a single cube.
    """
    _spatial_plot(
        "contourf", cube, filename, sequence_coordinate, stamp_coordinate, **kwargs
    )
    return cube


def spatial_pcolormesh_plot(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    filename: str | None = None,
    sequence_coordinate: str = "time",
    stamp_coordinate: str = "realization",
    strict_title: bool = False,
    **kwargs,
) -> iris.cube.Cube:
    """Plot a spatial variable onto a map from a 2D, 3D, or 4D cube.

    A 2D spatial field can be plotted, but if the sequence_coordinate is present
    then a sequence of plots will be produced. Similarly if the stamp_coordinate
    is present then postage stamp plots will be produced.

    This function is significantly faster than ``spatial_contour_plot``,
    especially at high resolutions, and should be preferred unless contiguous
    contour areas are important.

    Parameters
    ----------
    cube: Cubes
        Iris cube or cubelist of the data to plot. Each cube should have two spatial dimensions,
        such as lat and lon, and may also have a another two dimension to be
        plotted sequentially and/or as postage stamp plots.
    filename: str, optional
        Name of the plot to write, used as a prefix for plot sequences. Defaults
        to the recipe name.
    sequence_coordinate: str, optional
        Coordinate about which to make a plot sequence. Defaults to ``"time"``.
        This coordinate must exist in the cube.
    stamp_coordinate: str, optional
        Coordinate about which to plot postage stamp plots. Defaults to
        ``"realization"``.
    strict_title: bool, optional
        Logical switch that if set to True will ensure that the MODEL_NAME
        string is not prepended to the plot title. The default is False.

    Returns
    -------
    Cubes
        The original cube/cubelist (so further operations can be applied).

    Raises
    ------
    ValueError
        If the cube doesn't have the right dimensions.
    """
    if isinstance(cubes, iris.cube.CubeList):
        for model_cube in cubes:
            _spatial_plot(
                "pcolormesh",
                model_cube,
                filename,
                sequence_coordinate,
                stamp_coordinate,
                strict_title,
                **kwargs,
            )
    elif isinstance(cubes, iris.cube.Cube):
        _spatial_plot(
            "pcolormesh",
            cubes,
            filename,
            sequence_coordinate,
            stamp_coordinate,
            strict_title,
            **kwargs,
        )
    return cubes


def spatial_multi_pcolormesh_plot(
    cube: iris.cube.Cube,
    overlay_cube: iris.cube.Cube | None = None,
    contour_cube: iris.cube.Cube | None = None,
    point_cube: iris.cube.Cube | None = None,
    filename: str | None = None,
    sequence_coordinate: str = "time",
    stamp_coordinate: str = "realization",
    **kwargs,
) -> iris.cube.Cube | iris.cube.CubeList:
    """Plot a set of spatial variables onto a map from a 2D, 3D, or 4D cube.

    A 2D basis cube spatial field can be plotted, but if the sequence_coordinate is present
    then a sequence of plots will be produced. Similarly if the stamp_coordinate
    is present then postage stamp plots will be produced.

    If specified, a masked overlay_cube can be overplotted on top of the base cube.

    If specified, contours of a contour_cube can be overplotted on top of those.

    If specified, a spatial scatter map of point_cube can be overplotted.

    For single-variable equivalent of this routine, use spatial_pcolormesh_plot.

    This function is significantly faster than ``spatial_contour_plot``,
    especially at high resolutions, and should be preferred unless contiguous
    contour areas are important.

    Parameters
    ----------
    cube: Cube
        Iris cube of the data to plot. It should have two spatial dimensions,
        such as lat and lon, and may also have two additional dimensions to be
        plotted sequentially and/or as postage stamp plots.
    overlay_cube: Cube, optional
        Iris cube of the data to plot as an overlay on top of basis cube. It should have two spatial dimensions,
        such as lat and lon, and may also have two additional dimensions to be
        plotted sequentially and/or as postage stamp plots. This is likely to be a masked cube in order not to hide the underlying basis cube.
        If not provided, output plot generated without overlay cube.
    contour_cube: Cube, optional
        Iris cube of the data to plot as a contour overlay on top of basis cube (and overlay_cube). It should have two spatial dimensions,
        such as lat and lon, and may also have two additional dimensions to be
        plotted sequentially and/or as postage stamp plots. If not provided, output plot generated without contours.
    point_cube: Cube, optional
        Iris cube of the data to plot as a scatter map overlay on top of basis cube (overlay_cube and/or contour_cube). It should have two
        spatial dimensions, such as lat and lon, but these can describe a 1-D cube (e.g. list of
        observation stations with lat/lon coordinates) and may also have two additional dimensions to be plotted sequentially and/or as
        postage stamp plots. If not provided, output plot generated without point-based layer.
    filename: str, optional
        Name of the plot to write, used as a prefix for plot sequences. Defaults
        to the recipe name.
    sequence_coordinate: str, optional
        Coordinate about which to make a plot sequence. Defaults to ``"time"``.
        This coordinate must exist in the cube.
    stamp_coordinate: str, optional
        Coordinate about which to plot postage stamp plots. Defaults to
        ``"realization"``.

    Returns
    -------
    Cubes: Cube | CubeList
        Containing the following cubes:
        Cube: Cube
            The original data cube.
        overlay_cube: Cube | None
            The original cube of the data to plot as an overlay on top of basis cube.
        contour_cube: Cube | None
            The original cube of the data to plot as a contour overlay on top of basis cube (and overlay_cube).
        point_cube: Cube | None
            The original cube of the data to plot as a scatter map overlay on top of basis cube (overlay_cube and/or contour_cube).


    Raises
    ------
    ValueError
        If the cube doesn't have the right dimensions.
    TypeError
        If the cube isn't a single cube.
    """
    _spatial_plot(
        "pcolormesh",
        cube,
        filename,
        sequence_coordinate,
        stamp_coordinate,
        overlay_cube=overlay_cube,
        contour_cube=contour_cube,
        point_cube=point_cube,
    )

    cubes = iris.cube.CubeList([cube])
    for optional_cube in (overlay_cube, contour_cube, point_cube):
        if optional_cube is not None:
            cubes.append(optional_cube)

    return cubes if len(cubes) > 1 else cubes[0]


def vector_plot(
    cube_u: iris.cube.Cube,
    cube_v: iris.cube.Cube,
    filename: str | None = None,
    sequence_coordinate: str = "time",
    **kwargs,
) -> iris.cube.CubeList:
    """Plot a vector plot based on the input u and v components."""
    recipe_title = get_recipe_metadata().get("title", "Vector_plot")

    # Cubes must have a matching sequence coordinate.
    try:
        # Check that the u and v cubes have the same sequence coordinate.
        if cube_u.coord(sequence_coordinate) != cube_v.coord(sequence_coordinate):
            raise ValueError("Coordinates do not match.")
    except (iris.exceptions.CoordinateNotFoundError, ValueError) as err:
        raise ValueError(
            f"Cubes should have matching {sequence_coordinate} coordinate:\n{cube_u}\n{cube_v}"
        ) from err

    # Create a plot for each value of the sequence coordinate.
    plot_index = []
    nplot = np.size(cube_u[0].coord(sequence_coordinate).points)
    for cube_u_slice, cube_v_slice in zip(
        cube_u.slices_over(sequence_coordinate),
        cube_v.slices_over(sequence_coordinate),
        strict=True,
    ):
        # Format the coordinate value in a unit appropriate way.
        seq_coord = cube_u_slice.coord(sequence_coordinate)
        plot_title, plot_filename = _set_title_and_filename(
            seq_coord, nplot, recipe_title, filename
        )

        # Do the actual plotting.
        _plot_and_save_vector_plot(
            cube_u_slice,
            cube_v_slice,
            filename=plot_filename,
            title=plot_title,
            method="pcolormesh",
        )
        plot_index.append(plot_filename)

    # Add list of plots to plot metadata.
    complete_plot_index = _append_to_plot_index(plot_index)

    # Make a page to display the plots.
    _make_plot_html_page(complete_plot_index)

    return iris.cube.CubeList([cube_u, cube_v])


def _plot_and_save_spatial_plot(
    cube: iris.cube.Cube,
    filename: str,
    title: str,
    method: Literal["contourf", "pcolormesh", "scatter"],
    overlay_cube: iris.cube.Cube | None = None,
    contour_cube: iris.cube.Cube | None = None,
    point_cube: iris.cube.Cube | None = None,
    **kwargs,
):
    """Plot and save a spatial plot.

    Parameters
    ----------
    cube: Cube
        2 dimensional (lat and lon) Cube of the data to plot.
    filename: str
        Filename of the plot to write.
    title: str
        Plot title.
    method: "contourf" | "pcolormesh" | "scatter"
        The plotting method to use
        Select choice of "contourf" or "pcolormesh" for gridded data. Use "scatter" for point-based data.
    overlay_cube: Cube, optional
        Optional 2 dimensional (lat and lon) Cube of data to overplot on top of base cube
    contour_cube: Cube, optional
        Optional 2 dimensional (lat and lon) Cube of data to overplot as contours over base cube
    point_cube: Cube, optional
        Optional 1 dimensional (e.g. list of points) or 2 dimensional (lat and lon) Cube of data to overplot as map of scatter points over base cube
    """
    # Setup plot details, size, resolution, etc.
    fig = plt.figure(figsize=(10, 10), facecolor="w", edgecolor="k")

    # Specify the color bar
    cmap, levels, norm = colorbar_map_levels(cube)

    # If overplotting, set required colorbars
    if overlay_cube:
        over_cmap, over_levels, over_norm = colorbar_map_levels(overlay_cube)
    if contour_cube:
        cntr_cmap, cntr_levels, cntr_norm = colorbar_map_levels(contour_cube)

    # Setup plot map projection, extent and coastlines and borderlines.
    axes = _setup_spatial_map(cube, fig, cmap)

    # Set colorscale bounds
    try:
        vmin = min(levels)
        vmax = max(levels)
    except TypeError:
        vmin, vmax = None, None
    # Ensure to use norm and not vmin/vmax if levels are defined.
    if norm is not None:
        vmin = None
        vmax = None
        logger.debug("Plotting using defined levels.")

    # Plot the field.
    if method == "contourf":
        plot = iplt.contourf(cube, cmap=cmap, levels=levels, norm=norm)
    elif method == "pcolormesh":
        plot = iplt.pcolormesh(cube, cmap=cmap, norm=norm, vmin=vmin, vmax=vmax)
    elif method == "scatter":
        # Scatter plot of the field. The marker size is chosen to give
        # symbols that decrease in size as the number of data points
        # increases, although the fraction of the figure covered by
        # symbols increases roughly as N^(1/2), disregarding overlaps,
        # and has been selected for the default figure size of (10, 10).
        # Should this be changed, the marker size should be adjusted in
        # proportion to the area of the figure.
        mrk_size = int(np.sqrt(2500000.0 / len(cube.data)))
        lat_axis, lon_axis = get_cube_yxcoordname(cube)
        plot = iplt.scatter(
            cube.coord(lon_axis),
            cube.coord(lat_axis),
            c=cube.data[:],
            s=mrk_size,
            cmap=cmap,
            edgecolors="k",
            norm=norm,
            vmin=vmin,
            vmax=vmax,
        )
    else:
        raise ValueError(f"Unknown plotting method: {method}")

    # Overplot overlay field, if required
    if overlay_cube:
        try:
            over_vmin = min(over_levels)
            over_vmax = max(over_levels)
        except TypeError:
            over_vmin, over_vmax = None, None
        if over_norm is not None:
            over_vmin = None
            over_vmax = None
        overlay = iplt.pcolormesh(
            overlay_cube,
            cmap=over_cmap,
            norm=over_norm,
            alpha=0.8,
            vmin=over_vmin,
            vmax=over_vmax,
        )
    # Overplot contour field, if required, with contour labelling.
    if contour_cube:
        contour = iplt.contour(
            contour_cube,
            colors="darkgray",
            levels=cntr_levels,
            norm=cntr_norm,
            alpha=0.5,
            linestyles="--",
            linewidths=1,
        )
        plt.clabel(contour)
    # Overplot valid elements of point-based field, if required.
    # Check for non-masked points only to avoid plotting missing data.
    if point_cube:
        mrk_size = int(np.sqrt(2500000.0 / len(point_cube.data)))
        lat_axis, lon_axis = get_cube_yxcoordname(point_cube)
        lon_coord = point_cube.coord(lon_axis)
        lat_coord = point_cube.coord(lat_axis)
        valid = ~point_cube.data.mask
        valid_lon = iris.coords.AuxCoord(
            lon_coord.points[valid],
            standard_name=lon_coord.standard_name,
            units=lon_coord.units,
            coord_system=lon_coord.coord_system,
        )
        valid_lat = iris.coords.AuxCoord(
            lat_coord.points[valid],
            standard_name=lat_coord.standard_name,
            units=lat_coord.units,
            coord_system=lat_coord.coord_system,
        )
        iplt.scatter(
            valid_lon,
            valid_lat,
            c=point_cube.data[valid],
            s=mrk_size,
            cmap=cmap,
            edgecolors="k",
            norm=norm,
            vmin=vmin,
            vmax=vmax,
        )

    # Check to see if transect, and if so, adjust y axis.
    if is_transect(cube):
        if "pressure" in [coord.name() for coord in cube.coords()]:
            axes.invert_yaxis()
            axes.set_yscale("log")
            axes.set_ylim(1100, 100)
        # If both model_level_number and level_height exists, iplt can construct
        # plot as a function of height above orography (NOT sea level).
        elif {"model_level_number", "level_height"}.issubset(
            {coord.name() for coord in cube.coords()}
        ):
            axes.set_yscale("log")

        axes.set_title(
            f"{title}\n"
            f"Start Lat: {cube.attributes['transect_coords'].split('_')[0]}"
            f" Start Lon: {cube.attributes['transect_coords'].split('_')[1]}"
            f" End Lat: {cube.attributes['transect_coords'].split('_')[2]}"
            f" End Lon: {cube.attributes['transect_coords'].split('_')[3]}",
            fontsize=16,
        )

        # Inset code
        axins = inset_axes(
            axes,
            width="20%",
            height="20%",
            loc="upper right",
            axes_class=GeoAxes,
            axes_kwargs={"map_projection": ccrs.PlateCarree()},
        )

        # Slightly transparent to reduce plot blocking.
        axins.patch.set_alpha(0.4)

        axins.coastlines(resolution="50m")
        axins.add_feature(cfeature.BORDERS, linewidth=0.3)

        SLat, SLon, ELat, ELon = (
            float(coord) for coord in cube.attributes["transect_coords"].split("_")
        )

        # Draw line between them
        axins.plot(
            [SLon, ELon], [SLat, ELat], color="black", transform=ccrs.PlateCarree()
        )

        # Plot points (note: lon, lat order for Cartopy)
        axins.plot(SLon, SLat, marker="x", color="green", transform=ccrs.PlateCarree())
        axins.plot(ELon, ELat, marker="x", color="red", transform=ccrs.PlateCarree())

        lon_min, lon_max = sorted([SLon, ELon])
        lat_min, lat_max = sorted([SLat, ELat])

        # Midpoints
        lon_mid = (lon_min + lon_max) / 2
        lat_mid = (lat_min + lat_max) / 2

        # Maximum half-range
        half_range = max(lon_max - lon_min, lat_max - lat_min) / 2
        if half_range == 0:  # points identical → provide small default
            half_range = 1

        # Set square extent
        axins.set_extent(
            [
                lon_mid - half_range,
                lon_mid + half_range,
                lat_mid - half_range,
                lat_mid + half_range,
            ],
            crs=ccrs.PlateCarree(),
        )

        # Ensure square aspect
        axins.set_aspect("equal")

    else:
        # Add title.
        axes.set_title(title, fontsize=16)

    # Adjust padding if spatial plot or transect
    if is_transect(cube):
        yinfopad = -0.1
        ycbarpad = 0.1
    else:
        yinfopad = 0.01
        ycbarpad = 0.042

    # Add watermark with min/max/mean. Currently not user togglable.
    # In the bbox dictionary, fc and ec are hex colour codes for grey shade.
    cube_min, cube_max, cube_mean = calc_array_stats(cube.data)
    axes.annotate(
        f"Min: {np.nanmin(cube.data):.3g} Max: {np.nanmax(cube.data):.3g} Mean: {np.nanmean(cube.data):.3g}",
        xy=(0.025, yinfopad),
        xycoords="axes fraction",
        xytext=(-5, 5),
        textcoords="offset points",
        ha="left",
        va="bottom",
        size=11,
        bbox={"boxstyle": "round", "fc": "#cccccc", "ec": "#808080", "alpha": 0.9},
    )

    # Add secondary colour bar for overlay_cube field if required.
    if overlay_cube:
        cbarB = fig.colorbar(
            overlay, orientation="horizontal", location="bottom", pad=0.0, shrink=0.7
        )
        cbarB.set_label(label=f"{overlay_cube.name()} ({overlay_cube.units})", size=14)
        # add ticks and tick_labels for every levels if less than 20 levels exist
        if over_levels is not None and len(over_levels) < 20:
            cbarB.set_ticks(over_levels)
            cbarB.set_ticklabels([f"{level:.2f}" for level in over_levels])
            if any(
                var in overlay_cube.name()
                for var in ("rainfall", "snowfall", "visibility")
            ):
                cbarB.set_ticklabels([f"{level:.3g}" for level in over_levels])
            logger.debug("Set secondary colorbar ticks and labels.")

    # Add main colour bar.
    cbar = fig.colorbar(
        plot, orientation="horizontal", location="bottom", pad=ycbarpad, shrink=0.7
    )

    cbar.set_label(label=f"{cube.name()} ({cube.units})", size=14)
    # add ticks and tick_labels for every levels if less than 20 levels exist
    if levels is not None and len(levels) < 20:
        cbar.set_ticks(levels)
        cbar.set_ticklabels([f"{level:.2f}" for level in levels])
        if any(var in cube.name() for var in ("rainfall", "snowfall", "visibility")):
            cbar.set_ticklabels([f"{level:.3g}" for level in levels])
        # Tick labels for rainfall rates from Nimrod radar data.
        if "rainfall rate composite" in cube.name():
            cbar.set_ticklabels([f"{level:.3g}" for level in levels])
        # Tick labels for rain accumulations from Nimrod radar data.
        if "rain accumulation" in cube.name():
            cbar.set_ticklabels([f"{level:.3g}" for level in levels])
        if "wts accumulation" in cube.name():
            tick_levels = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]
            cbar.minorticks_off()
            cbar.set_ticks(tick_levels)
            cbar.set_ticklabels([f"{level:.3g}" for level in tick_levels])
            cbar.set_label(label=f"{cube.name()}", size=14)
        # Tick labels for model rainfall data.
        if "surface_microphysical" in cube.name():
            cbar.set_ticklabels([f"{level:.3g}" for level in levels])
        # Tick labels for Nimrod weights data.
        logger.debug("Set colorbar ticks and labels.")

    # Save plot.
    _save_close_figure(fig, "spatial", filename)


def _plot_and_save_postage_stamp_spatial_plot(
    cube: iris.cube.Cube,
    filename: str,
    stamp_coordinate: str,
    title: str,
    method: Literal["contourf", "pcolormesh"],
    overlay_cube: iris.cube.Cube | None = None,
    contour_cube: iris.cube.Cube | None = None,
    **kwargs,
):
    """Plot postage stamp spatial plots from an ensemble.

    Parameters
    ----------
    cube: Cube
        Iris cube of data to be plotted. It must have the stamp coordinate.
    filename: str
        Filename of the plot to write.
    stamp_coordinate: str
        Coordinate that becomes different plots.
    method: "contourf" | "pcolormesh"
        The plotting method to use.
    overlay_cube: Cube, optional
        Optional 2 dimensional (lat and lon) Cube of data to overplot on top of base cube
    contour_cube: Cube, optional
        Optional 2 dimensional (lat and lon) Cube of data to overplot as contours over base cube

    Raises
    ------
    ValueError
        If the cube doesn't have the right dimensions.
    """
    # Use the smallest square grid that will fit the members.
    nmember = len(cube.coord(stamp_coordinate).points)
    grid_rows = int(math.sqrt(nmember))
    grid_size = math.ceil(nmember / grid_rows)

    fig = plt.figure(
        figsize=(10, 10 * max(grid_rows / grid_size, 0.5)), facecolor="w", edgecolor="k"
    )

    # Specify the color bar
    cmap, levels, norm = colorbar_map_levels(cube)
    # If overplotting, set required colorbars
    if overlay_cube:
        over_cmap, over_levels, over_norm = colorbar_map_levels(overlay_cube)
    if contour_cube:
        cntr_cmap, cntr_levels, cntr_norm = colorbar_map_levels(contour_cube)

    # Make a subplot for each member.
    for member, subplot in zip(
        cube.slices_over(stamp_coordinate),
        range(1, grid_size * grid_rows + 1),
        strict=False,
    ):
        # Setup subplot map projection, extent and coastlines and borderlines.
        axes = _setup_spatial_map(
            member, fig, cmap, grid_size=(grid_rows, grid_size), subplot=subplot
        )
        if method == "contourf":
            # Filled contour plot of the field.
            plot = iplt.contourf(member, cmap=cmap, levels=levels, norm=norm)
        elif method == "pcolormesh":
            if levels is not None:
                vmin = min(levels)
                vmax = max(levels)
            else:
                logger.info("Unknown vmin and vmax range.")
                vmin, vmax = None, None
            # pcolormesh plot of the field and ensure to use norm and not vmin/vmax
            # if levels are defined.
            if norm is not None:
                vmin = None
                vmax = None
            # pcolormesh plot of the field.
            plot = iplt.pcolormesh(member, cmap=cmap, norm=norm, vmin=vmin, vmax=vmax)
        else:
            raise ValueError(f"Unknown plotting method: {method}")

        # Overplot overlay field, if required
        realization = member.coord(stamp_coordinate).points[0]

        plot_cube = overlay_cube.extract(iris.Constraint(realization=realization))
        if overlay_cube:
            try:
                over_vmin = min(over_levels)
                over_vmax = max(over_levels)
            except TypeError:
                over_vmin, over_vmax = None, None
            if over_norm is not None:
                over_vmin = None
                over_vmax = None
            iplt.pcolormesh(
                plot_cube,
                cmap=over_cmap,
                norm=over_norm,
                alpha=0.6,
                vmin=over_vmin,
                vmax=over_vmax,
            )
        # Overplot contour field, if required
        if contour_cube:
            iplt.contour(
                plot_cube,
                colors="darkgray",
                levels=cntr_levels,
                norm=cntr_norm,
                alpha=0.6,
                linestyles="--",
                linewidths=1,
            )
        mtitle = _set_postage_stamp_title(member.coord(stamp_coordinate))
        axes.set_title(f"{mtitle}")

    # Put the shared colorbar in its own axes.
    colorbar_axes = fig.add_axes([0.15, 0.05, 0.7, 0.03])
    colorbar = fig.colorbar(
        plot, colorbar_axes, orientation="horizontal", pad=0.042, shrink=0.7
    )
    colorbar.set_label(f"{cube.name()} ({cube.units})", size=14)

    # Overall figure title.
    fig.suptitle(title, fontsize=16)

    # Save plot.
    _save_close_figure(fig, "contour postate stamp", filename)


def _plot_and_save_vector_plot(
    cube_u: iris.cube.Cube,
    cube_v: iris.cube.Cube,
    filename: str,
    title: str,
    method: Literal["contourf", "pcolormesh"],
    **kwargs,
):
    """Plot and save a 2D vector plot.

    Parameters
    ----------
    cube_u: Cube
        2 dimensional Cube of u component of the data.
    cube_v: Cube
        2 dimensional Cube of v component of the data.
    filename: str
        Filename of the plot to write.
    title: str
        Plot title.
    """
    fig = plt.figure(figsize=(10, 10), facecolor="w", edgecolor="k")
    # Create a cube containing the magnitude of the vector field.
    cube_vec_mag = (cube_u**2 + cube_v**2) ** 0.5
    cube_vec_mag.rename(f"{cube_u.long_name}_{cube_v.long_name}_magnitude")
    if "eastward_wind" in cube_u.long_name and "northward_wind" in cube_v.long_name:
        cube_vec_mag.rename(
            "wind_speed" + cube_u.long_name.replace("eastward_wind", "")
        )

    # Specify the color bar
    cmap, levels, norm = colorbar_map_levels(cube_vec_mag)

    # Setup plot map projection, extent and coastlines and borderlines.
    axes = _setup_spatial_map(cube_vec_mag, fig, cmap)

    if method == "contourf":
        # Filled contour plot of the field.
        plot = iplt.contourf(cube_vec_mag, cmap=cmap, levels=levels, norm=norm)
    elif method == "pcolormesh":
        try:
            vmin = min(levels)
            vmax = max(levels)
        except TypeError:
            vmin, vmax = None, None
        # pcolormesh plot of the field and ensure to use norm and not vmin/vmax
        # if levels are defined.
        if norm is not None:
            vmin = None
            vmax = None
        plot = iplt.pcolormesh(cube_vec_mag, cmap=cmap, norm=norm, vmin=vmin, vmax=vmax)
    else:
        raise ValueError(f"Unknown plotting method: {method}")

    # Check to see if transect, and if so, adjust y axis.
    if is_transect(cube_vec_mag):
        if "pressure" in [coord.name() for coord in cube_vec_mag.coords()]:
            axes.invert_yaxis()
            axes.set_yscale("log")
            axes.set_ylim(1100, 100)
        # If both model_level_number and level_height exists, iplt can construct
        # plot as a function of height above orography (NOT sea level).
        elif {"model_level_number", "level_height"}.issubset(
            {coord.name() for coord in cube_vec_mag.coords()}
        ):
            axes.set_yscale("log")

        axes.set_title(
            f"{title}\n"
            f"Start Lat: {cube_vec_mag.attributes['transect_coords'].split('_')[0]}"
            f" Start Lon: {cube_vec_mag.attributes['transect_coords'].split('_')[1]}"
            f" End Lat: {cube_vec_mag.attributes['transect_coords'].split('_')[2]}"
            f" End Lon: {cube_vec_mag.attributes['transect_coords'].split('_')[3]}",
            fontsize=16,
        )

    else:
        # Add title.
        axes.set_title(title, fontsize=16)

    # Add watermark with min/max/mean. Currently not user togglable.
    # In the bbox dictionary, fc and ec are hex colour codes for grey shade.
    cube_min, cube_max, cube_mean = calc_array_stats(cube_vec_mag.data)
    axes.annotate(
        f"Min: {cube_min:.3g} Max: {cube_max:.3g} Mean: {cube_mean:.3g}",
        xy=(0.05, -0.05),
        xycoords="axes fraction",
        xytext=(-5, 5),
        textcoords="offset points",
        ha="right",
        va="bottom",
        size=11,
        bbox={"boxstyle": "round", "fc": "#cccccc", "ec": "#808080", "alpha": 0.9},
    )

    # Add colour bar.
    cbar = fig.colorbar(plot, orientation="horizontal", pad=0.042, shrink=0.7)
    cbar.set_label(label=f"{cube_vec_mag.name()} ({cube_vec_mag.units})", size=14)
    # add ticks and tick_labels for every levels if less than 20 levels exist
    if levels is not None and len(levels) < 20:
        cbar.set_ticks(levels)
        cbar.set_ticklabels([f"{level:.1f}" for level in levels])

    # 30 barbs along the longest axis of the plot, or a barb per point for data
    # with less than 30 points.
    step = max(max(cube_u.shape) // 30, 1)
    iplt.quiver(cube_u[::step, ::step], cube_v[::step, ::step], pivot="middle")

    # Save plot.
    _save_close_figure(fig, "vector", filename)


def _spatial_plot(
    method: Literal["contourf", "pcolormesh", "scatter"],
    cube: iris.cube.Cube,
    filename: str | None,
    sequence_coordinate: str,
    stamp_coordinate: str,
    strict_title: bool = False,
    overlay_cube: iris.cube.Cube | None = None,
    contour_cube: iris.cube.Cube | None = None,
    point_cube: iris.cube.Cube | None = None,
    **kwargs,
):
    """Plot a spatial variable onto a map from a 2D, 3D, or 4D cube.

    A 2D spatial field can be plotted, but if the sequence_coordinate is present
    then a sequence of plots will be produced. Similarly if the stamp_coordinate
    is present then postage stamp plots will be produced.

    If any optional overlay_cube, contour_cube or point_cube are specified, multiple data layers can
    be overplotted on the same figure.

    Parameters
    ----------
    method: "contourf" | "pcolormesh" | "scatter"
        The plotting method to use.
        Select choice of "contourf" or "pcolormesh" for gridded data.
        Use "scatter" for point-based data.
    cube: Cube
        Iris cube of the data to plot. It should have two spatial dimensions,
        such as lat and lon, and may also have a another two dimension to be
        plotted sequentially and/or as postage stamp plots.
    filename: str | None
        Name of the plot to write, used as a prefix for plot sequences. If None
        uses the recipe name.
    sequence_coordinate: str
        Coordinate about which to make a plot sequence. Defaults to ``"time"``.
        This coordinate must exist in the cube.
    stamp_coordinate: str
        Coordinate about which to plot postage stamp plots. Defaults to
        ``"realization"``.
    strict_title: bool, optional
        Logical switch that if set to True will ensure that the MODEL_NAME
        string is not prepended to the plot title. The default is False.
    overlay_cube: Cube | None, optional
        Optional 2 dimensional (lat and lon) Cube of data to overplot on top of base cube
    contour_cube: Cube | None, optional
        Optional 2 dimensional (lat and lon) Cube of data to overplot as contours over base cube
    point_cube: Cube | None, optional
        Optional 1 dimensional (e.g. list of points) or 2 dimensional (lat and lon) Cube of data to overplot as map of scatter points over base cube

    Raises
    ------
    ValueError
        If the cube doesn't have the right dimensions.
    TypeError
        If the cube isn't a single cube.
    """
    # Ensure we've got a single cube.
    cube = check_single_cube(cube)

    # Set title based on recipe metadata or use cube name
    recipe_title = get_recipe_metadata().get("title", cube.name())

    # Check if there is a valid stamp coordinate in cube dimensions.
    if stamp_coordinate == "realization":
        stamp_coordinate = check_stamp_coordinate(cube)

    # Make postage stamp plots if stamp_coordinate exists and has more than a
    # single point.
    plotting_func = _plot_and_save_spatial_plot
    try:
        if cube.coord(stamp_coordinate).shape[0] > 1:
            plotting_func = _plot_and_save_postage_stamp_spatial_plot
    except iris.exceptions.CoordinateNotFoundError:
        pass

    # Produce a geographical scatter plot if the data have a
    # dimension called observation or model_obs_error
    if any(
        crd.var_name == "station"
        or crd.var_name == "Station_Name"
        or crd.var_name == "model_obs_error"
        for crd in cube.coords()
    ):
        plotting_func = _plot_and_save_spatial_plot
        method = "scatter"

    # Must have a sequence coordinate.
    try:
        cube.coord(sequence_coordinate)
    except iris.exceptions.CoordinateNotFoundError as err:
        raise ValueError(f"Cube must have a {sequence_coordinate} coordinate.") from err

    # Create a plot for each value of the sequence coordinate.
    plot_index = []
    nplot = np.size(cube.coord(sequence_coordinate).points)

    for iseq, cube_slice in enumerate(cube.slices_over(sequence_coordinate)):
        # Set plot titles and filename
        seq_coord = cube_slice.coord(sequence_coordinate)

        if "model_name" in cube.attributes:
            model_name = cube.attributes["model_name"]
        else:
            model_name = None
        if strict_title:
            model_name = None

        plot_title, plot_filename = _set_title_and_filename(
            seq_coord, nplot, recipe_title, filename, model_name=model_name
        )

        # Extract sequence slice for overlay_cube, contour_cube and point_cube if required.
        overlay_slice = slice_over_maybe(overlay_cube, sequence_coordinate, iseq)
        contour_slice = slice_over_maybe(contour_cube, sequence_coordinate, iseq)
        point_slice = slice_over_maybe(point_cube, sequence_coordinate, iseq)

        # Do the actual plotting.
        plotting_func(
            cube_slice,
            filename=plot_filename,
            stamp_coordinate=stamp_coordinate,
            title=plot_title,
            method=method,
            overlay_cube=overlay_slice,
            contour_cube=contour_slice,
            point_cube=point_slice,
            **kwargs,
        )
        plot_index.append(plot_filename)

    # Add list of plots to plot metadata.
    complete_plot_index = _append_to_plot_index(plot_index)

    # Make a page to display the plots.
    _make_plot_html_page(complete_plot_index)
