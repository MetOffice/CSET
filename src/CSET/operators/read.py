# © Crown copyright, Met Office (2022-2025) and CSET contributors.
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

"""Operators for reading various types of files from disk."""

import ast
import datetime
import functools
import glob
import inspect
import itertools
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

import cartopy.crs as ccrs
import dask
import iris
import iris.coord_systems
import iris.coords
import iris.cube
import iris.exceptions
import iris.util
import numpy as np
from iris._constraints import ConstraintCombination
from iris.analysis.cartography import rotate_pole, rotate_winds

from CSET._common import iter_maybe
from CSET.operators._stash_to_lfric import STASH_TO_LFRIC
from CSET.operators._utils import (
    get_cube_coordindex,
    get_cube_yxcoordname,
    get_xy_coords,
    is_spatialdim,
)

logger = logging.getLogger(__name__)

_HAS_RECURSE_SYMLINKS = "recurse_symlinks" in inspect.signature(Path.rglob).parameters


class NoDataError(FileNotFoundError):
    """Error that no data has been loaded."""


def _probe_variables(file_paths: list[str] | str):
    """Return variables in input data using CSET-normalised long names.

    Files are loaded using the standard CSET loading callbacks, so UM STASH
    codes are mapped to their corresponding LFRic names where possible.
    """
    # Use _load_model to make use of normalisation callbacks.
    cubes = _load_model(file_paths, model_name=None, constraint=None)

    variables = {cube.long_name for cube in cubes if cube.long_name is not None}

    # Add 10m wind, if eastward and northward wind exist.
    if "eastward_wind_at_10m" in variables and "northward_wind_at_10m" in variables:
        variables.add("wind_speed_at_10m")

    return sorted(variables)


def _get_version_and_key(fname):
    """Extract version and parent path for searched ancillary files.

    Returns possible file versions, excluding version directories.
    """
    parts = []
    version = None

    for part in fname.parts:
        if match := re.fullmatch(r"v([1-9]\d*)", part):
            version = int(match.group(1))
        else:
            parts.append(part)

    return version, tuple(parts[:-1])


def read_cube(
    file_paths: list[str] | str,
    constraint: iris.Constraint | None = None,
    model_names: list[str] | str | None = None,
    subarea_type: str | None = None,
    subarea_extent: list[float] | None = None,
    **kwargs,
) -> iris.cube.Cube:
    """Read a single cube from files.

    Read operator that takes a path string (can include shell-style glob
    patterns), and loads the cube matching the constraint. If any paths point to
    directory, all the files contained within are loaded.

    Ensemble data can also be loaded. If it has a realization coordinate
    already, it will be directly used. If not, it will have its member number
    guessed from the filename, based on one of several common patterns. For
    example the pattern *emXX*, where XX is the realization.

    Deterministic data will be loaded with a realization of 0, allowing it to be
    processed in the same way as ensemble data.

    Arguments
    ---------
    file_paths: str | list[str]
        Path or paths to where .pp/.nc files are located
    constraint: iris.Constraint | iris.ConstraintCombination, optional
        Constraints to filter data by. Defaults to unconstrained.
    model_names: str | list[str], optional
        Names of the models that correspond to respective paths in file_paths.
    subarea_type: "gridcells" | "modelrelative" | "realworld", optional
        Whether to constrain data by model relative coordinates or real world
        coordinates.
    subarea_extent: list, optional
        List of coordinates to constraint data by, in order lower latitude,
        upper latitude, lower longitude, upper longitude.

    Returns
    -------
    cubes: iris.cube.Cube
        Cube loaded

    Raises
    ------
    FileNotFoundError
        If the provided path does not exist
    ValueError
        If the constraint doesn't produce a single cube.
    """
    cubes = read_cubes(
        file_paths=file_paths,
        constraint=constraint,
        model_names=model_names,
        subarea_type=subarea_type,
        subarea_extent=subarea_extent,
    )
    # Check filtered cubes is a CubeList containing one cube.
    if len(cubes) == 1:
        return cubes[0]
    else:
        raise ValueError(
            f"Constraint doesn't produce single cube: {constraint}\n{cubes}"
        )


def read_cubes(
    file_paths: list[str] | str,
    constraint: iris.Constraint | None = None,
    model_names: str | list[str] | None = None,
    subarea_type: str | None = None,
    subarea_extent: list | None = None,
    preserve_attributes: str | list[str] | None = None,
    mask_qc_flags: list[int] | None = None,
    remove_duplicates: bool = False,
    **kwargs,
) -> iris.cube.CubeList:
    """Read cubes from files.

    Read operator that takes a path string (can include shell-style glob
    patterns), and loads the cubes matching the constraint. If any paths point
    to directory, all the files contained within are loaded.

    Ensemble data can also be loaded. If it has a realization coordinate
    already, it will be directly used. If not, it will have its member number
    guessed from the filename, based on one of several common patterns. For
    example the pattern *emXX*, where XX is the realization.

    Deterministic data will be loaded with a realization of 0, allowing it to be
    processed in the same way as ensemble data.

    Data output by XIOS (such as LFRic) has its per-file metadata removed so
    that the cubes merge across files.

    Arguments
    ---------
    file_paths: str | list[str]
        Path or paths to where .pp/.nc files are located. Can include globs.
    constraint: iris.Constraint | iris.ConstraintCombination, optional
        Constraints to filter data by. Defaults to unconstrained.
    model_names: str | list[str], optional
        Names of the models that correspond to respective paths in file_paths.
    subarea_type: str, optional
        Whether to constrain data by model relative coordinates or real world
        coordinates.
    subarea_extent: list[float], optional
        List of coordinates to constraint data by, in order lower latitude,
        upper latitude, lower longitude, upper longitude.
    preserve_attributes: str | list[str], optional
        Names of extra cube attributes to keep, in addition to those always
        preserved.
    mask_qc_flags: list[int], optional
        Quality-control flag values to mask out. Where a loaded cube has a
        companion ``qc_flag_<var_name>`` variable in the same file (as in the
        Cardington observations), points whose flag is in this list are masked.
        Cubes without a flag variable are unchanged. Defaults to no masking.
    remove_duplicates: bool, optional
        Drop identical cubes loaded more than once for a single input, which
        happens when several constraints match the same variable. Defaults to
        False.

    Returns
    -------
    cubes: iris.cube.CubeList
        Cubes loaded after being merged and concatenated.

    Raises
    ------
    FileNotFoundError
        If the provided path does not exist
    """
    # Get iterable of paths. Each path corresponds to 1 model.
    paths = iter_maybe(file_paths)
    model_names = iter_maybe(model_names)

    # flattens model_names if needed into one dimensional list.
    if model_names != (None,):
        flat = []
        for item in model_names:
            if isinstance(item, list):
                flat.extend(item)
            else:
                flat.append(item)
        model_names = flat

    # Check we have appropriate number of model names.
    if model_names != (None,) and len(model_names) != len(paths):
        raise ValueError(
            f"The number of model names ({len(model_names)}) should equal "
            f"the number of paths given ({len(paths)})."
        )

    # Load the data for each model into a CubeList per model.
    model_cubes = (
        _load_model(path, name, constraint, mask_qc_flags, remove_duplicates)
        for path, name in itertools.zip_longest(paths, model_names, fillvalue=None)
    )

    # Split out first model's cubes and mark it as the base for comparisons.
    cubes = next(model_cubes)
    for cube in cubes:
        # Use 1 to indicate True, as booleans can't be saved in NetCDF attributes.
        cube.attributes["cset_comparison_base"] = 1
    # Load the rest of the models.
    cubes.extend(itertools.chain.from_iterable(model_cubes))

    # Enable different point-based observation sources to be concatenated.
    cubes = _check_combine_point_observations(cubes)

    # Unify time units so different case studies can merge.
    iris.util.unify_time_units(cubes)

    # Select sub region.

    cubes = cutout_cubes(cubes, subarea_type, subarea_extent)

    # Clean unwanted cube attributes
    cubes = _clean_unwanted_cube_attributes(cubes, preserve_attributes)

    # Merge and concatenate cubes now metadata has been fixed.
    cubes = _merge_cubes_check_ensemble(cubes)
    cubes = cubes.concatenate()

    # Squeeze single valued coordinates into scalar coordinates.
    cubes = iris.cube.CubeList(iris.util.squeeze(cube) for cube in cubes)

    # Ensure dimension coordinates are bounded.
    for cube in cubes:
        for dim_coord in cube.coords(dim_coords=True):
            if (dim_coord.standard_name == "time") and (
                dim_coord.name()
                not in itertools.chain.from_iterable(
                    m.coord_names for m in cube.cell_methods if m.method != "point"
                )
            ):
                # Instantaneous time coordinate
                continue
            # Iris can't guess the bounds of a scalar coordinate.
            if not dim_coord.has_bounds() and dim_coord.shape[0] > 1:
                dim_coord.guess_bounds()

    logger.info("Loaded cubes: %s", cubes)
    if len(cubes) == 0:
        raise NoDataError("No cubes loaded, check your constraints!")
    return cubes


def _load_model(
    paths: str | list[str],
    model_name: str | None,
    constraint: iris.Constraint | None,
    mask_qc_flags: list[int] | None = None,
    remove_duplicates: bool = False,
) -> iris.cube.CubeList:
    """Load a single model's data into a CubeList."""
    input_files = _check_input_files(paths)
    # If unset, a constraint of None lets everything be loaded.
    logger.debug("Constraint: %s", constraint)
    cubes = iris.load(input_files, constraint, callback=_loading_callback)
    # If required, compute wind_speed from components.
    cubes = _compute_winds(cubes, constraint)

    if remove_duplicates:
        unique = iris.cube.CubeList()
        for cube in cubes:
            if not any(cube == kept for kept in unique):
                unique.append(cube)
        cubes = unique

    if mask_qc_flags:
        _mask_qc_flagged_data(cubes, input_files, mask_qc_flags)

    # Add model_name attribute to each cube to make it available at any further
    # step without needing to pass it as function parameter.
    if model_name is not None:
        for cube in cubes:
            cube.attributes["model_name"] = model_name
    return cubes


def _mask_qc_flagged_data(
    cubes: iris.cube.CubeList, input_files: list[Path], flag_values: list[int]
) -> None:
    """Mask, in place, points whose companion qc_flag_<var_name> is in flag_values."""
    flag_names = {f"qc_flag_{c.var_name}" for c in cubes if c.var_name}
    if not flag_names:
        return
    flag_cubes = iris.load(
        input_files, iris.Constraint(cube_func=lambda c: c.var_name in flag_names)
    )
    for cube in cubes:
        candidates = [f for f in flag_cubes if f.var_name == f"qc_flag_{cube.var_name}"]
        if not candidates:
            continue
        time_points = cube.coord("time").points
        flag = next(
            (
                f
                for f in candidates
                if f.shape == cube.shape
                and np.array_equal(f.coord("time").points, time_points)
            ),
            None,
        )
        if flag is None:
            raise ValueError(
                f"No qc flag matching the shape and times of {cube.var_name}."
            )
        flagged = dask.array.isin(
            dask.array.ma.filled(flag.core_data(), -1), list(flag_values)
        )
        cube.data = dask.array.ma.masked_where(flagged, cube.core_data())


def _check_input_files(input_paths: str | list[str]) -> list[Path]:
    """Get an iterable of files to load, and check that they all exist.

    Arguments
    ---------
    input_paths: list[str]
        List of paths to input files or directories. The path may itself contain
        glob patterns, but unlike in shells it will match directly first.

    Returns
    -------
    list[Path]
        A list of files to load.

    Raises
    ------
    FileNotFoundError:
        If the provided arguments don't resolve to at least one existing file.
    """
    files = []
    for raw_filename in iter_maybe(input_paths):
        # Match glob-like files first, if they exist.
        raw_path = Path(raw_filename)
        if raw_path.is_file():
            files.append(raw_path)
        else:
            for input_path in glob.glob(raw_filename):
                # Convert string paths into Path objects.
                input_path = Path(input_path)
                # Get the list of files in the directory, or use it directly.
                if input_path.is_dir():
                    logger.debug("Checking directory '%s' for files", input_path)
                    files.extend(p for p in input_path.iterdir() if p.is_file())
                else:
                    files.append(input_path)

        # If files not found, test if aiming to read ancillary directory path
        if len(files) == 0 or any(str(f).endswith(".nl") for f in files):
            files = _check_ancillary_path(raw_filename)

    files.sort()
    logger.info("Loading files:\n%s", "\n".join(str(path) for path in files))

    if len(files) == 0:
        raise FileNotFoundError(f"No files found for {input_paths}")
    return files


def _check_ancillary_path(raw_filename: str) -> list[Path]:
    """Test if reading ancillary directory path, and get an iterable of files to load. Checks potential filename against list of expected ancillary file types.

    Arguments
    ---------
    raw_filename: str
        Path to input files or directory of files. The path may itself contain
        glob patterns, but unlike in shells it will match directly first.

    Returns
    -------
    list[Path]
        A list of files to load.
    """
    files = []
    for input_path in glob.glob(raw_filename):
        # Convert string paths into Path objects.
        input_path = Path(input_path)
        # Get the list of files in the directory, or use it directly.
        if input_path.is_dir():
            ancil_list = {
                "qrparm.mask",
                "qrparm.landfrac",
                "qrparm.orog",
                "qrparm.orog_radiation_parameters",
                "qrparm.orog_wavedrag",
                "qrparm.hydtop",
                "qrparm.ash",
                "qrparm.soil.dust",
                "qrparm.soil",
                "qrparm.soil_roughness",
                "qrparm.urb.morph",
                "qrparm.MORUSES.morph",
                "qrparm.veg.frac",
                "qrparm.veg.frac.urb2t",
                "qrparm.veg.func",
                "qrclim.land",
                "qrclim.sea",
            }
            logger.debug("Checking directory '%s' for files", input_path)
            if _HAS_RECURSE_SYMLINKS:
                files.extend(
                    str(fname)
                    for fname in input_path.rglob("qr*.*", recurse_symlinks=True)
                    if fname.name in ancil_list
                )
            else:
                files.extend(
                    str(fname)
                    for fname in input_path.rglob("qr*.*")
                    if fname.name in ancil_list
                )

    # Some ancillary paths contain multiple versions of same filename.
    # Parse ancillary paths
    file_info = [(fname, *_get_version_and_key(fname)) for fname in map(Path, files)]

    # Determine latest version for each path excluding vN.
    latest_version = {}
    for _, version, key in file_info:
        if version is not None:
            latest_version[key] = max(
                version,
                latest_version.get(key, 0),
            )

    # Keep only files from the latest version
    files = [
        fname
        for fname, version, key in file_info
        if version is None or version == latest_version[key]
    ]

    # Only keep latest created file where duplicated files in path
    latest_files = {}
    for file in files:
        fname = Path(file)
        if (
            fname.name not in latest_files
            or fname.stat().st_mtime > latest_files[fname.name].stat().st_mtime
        ):
            latest_files[fname.name] = fname

    # Set rule for which veg.frac file to preserve if 2 versions exist
    if "qrparm.veg.frac" in latest_files and "qrparm.veg.frac.urb2t" in latest_files:
        logger.debug(
            "Found both qrparm.veg.frac and qrparm.veg.frac.urb2t; "
            "using qrparm.veg.frac.urb2t"
        )
        del latest_files["qrparm.veg.frac"]

    files = [str(fname) for fname in latest_files.values()]

    return files


def _merge_cubes_check_ensemble(cubes: iris.cube.CubeList):
    """Merge CubeList, renumbering realizations of 0 if required.

    An unsuccessful merge indicates common input cube attributes, most
    commonly from ensemble members missing an explicit realization
    coordinate. Therefore the members are renumbered before being merged
    again.
    """
    try:
        cubes = cubes.merge()
    except iris.exceptions.MergeError:
        _log_once(
            "Attempt to merge input CubeList failed. Attempting to iterate realization coords to enable merge.",
            level=logging.WARNING,
        )
        for ir, cube in enumerate(cubes):
            if cube.coord("realization").points == 0:
                cube.coord("realization").points = ir + 1
        cubes = cubes.merge()
    return cubes


def cutout_cubes(
    cubes: iris.cube.CubeList,
    subarea_type: Literal["gridcells", "realworld", "modelrelative"] | None,
    subarea_extent: list[float],
):
    """Cut out a subarea from a CubeList."""
    if subarea_type is None:
        logger.debug("Subarea selection is disabled.")
        return cubes

    if subarea_extent is None:
        logger.debug("No subarea extent provided, or using a preset extent.")
        return cubes

    # If selected, cutout according to number of grid cells to trim from each edge.
    cutout_cubes = iris.cube.CubeList()
    # Find spatial coordinates
    for cube in cubes:
        # Find dimension coordinates.
        lat_name, lon_name = get_cube_yxcoordname(cube)

        # Compute cutout based on number of cells to trim from edges.
        if subarea_type == "gridcells":
            logger.debug(
                "User requested LowerTrim: %s LeftTrim: %s UpperTrim: %s RightTrim: %s",
                subarea_extent[0],
                subarea_extent[1],
                subarea_extent[2],
                subarea_extent[3],
            )
            lat_points = np.sort(cube.coord(lat_name).points)
            lon_points = np.sort(cube.coord(lon_name).points)
            # Define cutout region using user provided cell points.
            lats = [lat_points[subarea_extent[0]], lat_points[-subarea_extent[2] - 1]]
            lons = [lon_points[subarea_extent[1]], lon_points[-subarea_extent[3] - 1]]

        # Compute cutout based on specified coordinate values.
        elif subarea_type == "realworld" or subarea_type == "modelrelative":
            # If not gridcells, cutout by requested geographic area,
            logger.debug(
                "User requested LLat: %s ULat: %s LLon: %s ULon: %s",
                subarea_extent[0],
                subarea_extent[1],
                subarea_extent[2],
                subarea_extent[3],
            )
            # Define cutout region using user provided coordinates.
            lats = np.array(subarea_extent[0:2])
            lons = np.array(subarea_extent[2:4])
            # Ensure cutout longitudes are within +/- 180.0 bounds.
            while lons[0] < -180.0:
                lons += 360.0
            while lons[1] > 180.0:
                lons -= 360.0
            # If the coordinate system is rotated we convert coordinates into
            # model-relative coordinates to extract the appropriate cutout.
            coord_system = cube.coord(lat_name).coord_system
            if subarea_type == "realworld" and isinstance(
                coord_system, iris.coord_systems.RotatedGeogCS
            ):
                lons, lats = rotate_pole(
                    lons,
                    lats,
                    pole_lon=coord_system.grid_north_pole_longitude,
                    pole_lat=coord_system.grid_north_pole_latitude,
                )
        else:
            raise ValueError("Unknown subarea_type:", subarea_type)

        x, y = get_xy_coords(cube)

        if (
            x.name() == "projection_x_coordinate"
            and y.name() == "projection_y_coordinate"
        ):
            cutout_cubes.append(_extract_projected_latlon(cube, lats, lons))
        else:
            # Do cutout and add to cutout_cubes.
            intersection_args = {lat_name: lats, lon_name: lons}
            logger.debug("Cutting out coords: %s", intersection_args)
            try:
                cutout_cubes.append(cube.intersection(**intersection_args))
            except IndexError as err:
                raise ValueError(
                    "Region cutout error. Check and update SUBAREA_EXTENT."
                    "Cutout region requested should be contained within data area. "
                    "Also check if cutout region requested is smaller than input grid spacing."
                ) from err

    return cutout_cubes


def _extract_projected_latlon(
    cube: iris.cube.Cube, lats: tuple[float, float], lons: tuple[float, float]
) -> iris.cube.Cube:
    cs_x = cube.coord("projection_x_coordinate").coord_system
    cs_y = cube.coord("projection_y_coordinate").coord_system

    if cs_x is None or cs_y is None:
        raise ValueError(
            f"{cube.name()!r} has no coordinate system on its projection coordinates."
        )
    if cs_x != cs_y:
        raise ValueError(
            f"{cube.name()!r} has mismatched coordinate systems: x={cs_x}, y={cs_y}."
        )

    crs = cs_x.as_cartopy_crs()

    x = cube.coord(axis="X", dim_coords=True)
    y = cube.coord(axis="Y", dim_coords=True)

    # make a meshgrid of the projected x and y points
    xx, yy = np.meshgrid(x.points, y.points)

    # convert to lat/lon
    lonlat = ccrs.PlateCarree().transform_points(crs, xx, yy)

    # grab the x and y dim, without the z dim ..
    grid_lon, grid_lat = lonlat[:, :, 0], lonlat[:, :, 1]

    # make a boolean area where if true then point is inside the
    # subarea cutout
    inside_subarea: np.array(bool) = (
        (lats[0] <= grid_lat)
        & (grid_lat <= lats[1])
        & (lons[0] <= grid_lon)
        & (grid_lon <= lons[1])
    )

    # if no values are true
    if not inside_subarea.any():
        raise ValueError(
            "Region cutout error. Check and update SUBAREA_EXTENT."
            "Cutout region requested should be contained within data area. "
            "Also check if cutout region requested is smaller than input grid spacing."
        )

    # Smallest block of rows/columns containing every point inside the box.
    rows = np.flatnonzero(inside_subarea.any(axis=1))
    cols = np.flatnonzero(inside_subarea.any(axis=0))

    index = [slice(None)] * cube.ndim
    index[cube.coord_dims(y)[0]] = slice(rows[0], rows[-1] + 1)
    index[cube.coord_dims(x)[0]] = slice(cols[0], cols[-1] + 1)

    return cube[tuple(index)]


def _clean_unwanted_cube_attributes(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    extra_attributes: str | list[str] | None = None,
) -> iris.cube.Cube | iris.cube.CubeList:
    """Remove unwanted cube attributes, apart from those in an exception list.

    This is run as a final step in read, so cube metadata fixing has already been done.
    """

    def _strip_attributes(
        obj: iris.cube.Cube | iris.coords.Coord, keep: list[str]
    ) -> None:
        """Remove all attributes not in keep, in place."""
        for attr in list(obj.attributes):
            if attr not in keep:
                obj.attributes.pop(attr, None)

    # List of cube attributes to preserve
    attrs_to_preserve = [
        "model_name",
        "cset_comparison_base",
        "STASH",
        "um_stash_source",
        *(iter_maybe(extra_attributes) if extra_attributes else []),
    ]

    # Iterate through each cube and check each attribute.
    for cube in iter_maybe(cubes):
        # remove unwanted cube attributes
        _strip_attributes(cube, attrs_to_preserve)
        for coord in cube.dim_coords + cube.aux_coords:
            # remove unwanted coord attributes
            _strip_attributes(coord, attrs_to_preserve)

    return cubes


def _loading_callback(cube: iris.cube.Cube, field, filename: str) -> iris.cube.Cube:
    """Compose together the needed callbacks into a single function."""
    # Most callbacks operate in-place, but save the cube when returned!
    _remove_cset_comparison_base_attribute_callback(cube)
    _realization_callback(cube)
    _um_normalise_callback(cube)
    _lfric_stash_source_callback(cube)
    _nimrod_normalise_callback(cube)
    cube = _lfric_time_coord_fix_callback(cube)
    _normalise_var0_varname(cube)
    cube = _fix_no_spatial_coords_callback(cube)
    _fix_spatial_coords_callback(cube)
    _fix_pressure_coord_callback(cube)
    _fix_um_radtime(cube)
    _fix_cell_methods(cube)
    cube = _convert_cube_units_callback(cube)
    cube = _grid_longitude_fix_callback(cube)
    _fix_lfric_cloud_base_altitude(cube)
    _proleptic_gregorian_fix(cube)
    _lfric_time_callback(cube)
    _lfric_forecast_period_callback(cube)
    cube = _fix_no_time_coords_callback(cube)
    _normalise_longname(cube)
    return cube


def _nimrod_normalise_callback(cube: iris.cube.Cube):
    """Normalise attributes that prevents NIMROD radar cubes from merging."""
    # Remove unwanted attributes.
    cube.attributes.pop("radar_sites", None)
    cube.attributes.pop("additional_radar_sites", None)
    cube.attributes.pop("recursive_filter_iterations", None)
    cube.attributes.pop("Probability methods", None)


def _remove_cset_comparison_base_attribute_callback(cube):
    """Remove ``cset_comparison_base`` attribute if present.

    This allows for reprocessing output previously saved by CSET.
    """
    cube.attributes.pop("cset_comparison_base", None)


def _realization_callback(cube):
    """Add a realization coordinate initialised to 0 if missing.

    This means deterministic and ensemble cubes can assume realization coordinate through the rest
    of the code.
    """
    # Only add if realization coordinate does not exist.
    if not cube.coords("realization"):
        cube.add_aux_coord(
            iris.coords.DimCoord(0, standard_name="realization", units="1")
        )


@functools.lru_cache(None)
def _log_once(msg, level=logging.WARNING):
    """Print a warning message, skipping recent duplicates."""
    logger.log(level, msg)


def _um_normalise_callback(cube: iris.cube.Cube):
    """Normalise UM STASH variable long names to LFRic variable names.

    Note standard names will remain associated with cubes where different.
    Long name will be used consistently in output filename and titles.
    """
    # Convert STASH to LFRic variable name
    if "STASH" in cube.attributes:
        stash = cube.attributes["STASH"]
        try:
            (name, grid) = STASH_TO_LFRIC[str(stash)]
            cube.long_name = name
        except KeyError:
            # Don't change cubes with unknown stash codes.
            _log_once(
                f"Unknown STASH code: {stash}. Please check file stash_to_lfric.py to update.",
                level=logging.WARNING,
            )


def _lfric_stash_source_callback(cube: iris.cube.Cube):
    """Add um stash source to LFRic data.

    The um_stash_source is a list of STASH codes for when an LFRic field maps to
    multiple UM fields, however it can be encoded in any order. This attribute
    is sorted to prevent this. This attribute is only present in LFRic data that
    has been converted to look like UM data.
    """
    # Sort STASH code list.
    stash_list = cube.attributes.get("um_stash_source")
    if stash_list:
        # Parse the string as a list, sort, then re-encode as a string.
        cube.attributes["um_stash_source"] = str(sorted(ast.literal_eval(stash_list)))


def _lfric_time_coord_fix_callback(cube: iris.cube.Cube) -> iris.cube.Cube:
    """Ensure the time coordinate is a DimCoord rather than an AuxCoord.

    The coordinate is converted and replaced if not. SLAMed LFRic data has this
    issue, though the coordinate satisfies all the properties for a DimCoord.
    Scalar time values are left as AuxCoords.
    """
    # This issue seems to come from iris's handling of NetCDF files where time
    # always ends up as an AuxCoord.
    if cube.coords("time"):
        time_coord = cube.coord("time")
        if (
            not isinstance(time_coord, iris.coords.DimCoord)
            and len(cube.coord_dims(time_coord)) == 1
        ):
            # Fudge the bounds to foil checking for strict monotonicity.
            if (
                time_coord.has_bounds()
                and (time_coord.bounds[-1][0] - time_coord.bounds[0][0]) < 1.0e-8
            ):
                time_coord.bounds = [
                    [
                        time_coord.bounds[i][0] + 1.0e-8 * float(i),
                        time_coord.bounds[i][1],
                    ]
                    for i in range(len(time_coord.bounds))
                ]
            iris.util.promote_aux_coord_to_dim_coord(cube, time_coord)
    return cube


def _grid_longitude_fix_callback(cube: iris.cube.Cube) -> iris.cube.Cube:
    """Check grid_longitude coordinates are in the range -180 deg to 180 deg.

    This is necessary if comparing two models with different conventions --
    for example, models where the prime meridian is defined as 0 deg or
    360 deg. If not in the range -180 deg to 180 deg, we wrap the grid_longitude
    so that it falls in this range. Checks are for near-180 bounds given
    model data bounds may not extend exactly to 0. or 360.
    Input cubes on non-rotated grid coordinates are not impacted.
    """
    try:
        y, x = get_cube_yxcoordname(cube)
    except ValueError:
        # Don't modify non-spatial cubes.
        return cube

    long_coord = cube.coord(x)
    # Wrap longitudes if rotated pole coordinates
    coord_system = long_coord.coord_system
    if x == "grid_longitude" and isinstance(
        coord_system, iris.coord_systems.RotatedGeogCS
    ):
        long_points = long_coord.points.copy()
        long_centre = np.median(long_points)
        while long_centre < -175.0:
            long_centre += 360.0
            long_points += 360.0
        while long_centre >= 175.0:
            long_centre -= 360.0
            long_points -= 360.0
        long_coord.points = long_points

        # Update coord bounds to be consistent with wrapping.
        if long_coord.has_bounds():
            long_coord.bounds = None
            long_coord.guess_bounds()

    return cube


def _fix_no_spatial_coords_callback(cube: iris.cube.Cube):
    import CSET.operators._utils as utils

    # Don't modify spatial cubes that already have spatial dimensions
    if utils.is_spatialdim(cube):
        return cube

    else:
        # attempt to get lat/long from cube attributes
        try:
            lat_min = cube.attributes.get("geospatial_lat_min")
            lat_max = cube.attributes.get("geospatial_lat_max")
            lon_min = cube.attributes.get("geospatial_lon_min")
            lon_max = cube.attributes.get("geospatial_lon_max")

            lon_val = (lon_min + lon_max) / 2.0
            lat_val = (lat_min + lat_max) / 2.0

            lat_coord = iris.coords.DimCoord(
                lat_val,
                standard_name="latitude",
                units="degrees_north",
                var_name="latitude",
                coord_system=iris.coord_systems.GeogCS(6371229.0),
                circular=True,
            )

            lon_coord = iris.coords.DimCoord(
                lon_val,
                standard_name="longitude",
                units="degrees_east",
                var_name="longitude",
                coord_system=iris.coord_systems.GeogCS(6371229.0),
                circular=True,
            )

            cube.add_aux_coord(lat_coord)
            cube.add_aux_coord(lon_coord)
            return cube

        # if lat/long are not in attributes, then return cube unchanged:
        except TypeError:
            return cube


def _fix_spatial_coords_callback(cube: iris.cube.Cube):
    """Check latitude and longitude coordinates name.

    This is necessary as some models define their grid as on rotated
    'grid_latitude' and 'grid_longitude' coordinates while others define
    the grid on non-rotated 'latitude' and 'longitude'.
    Cube dimensions need to be made consistent to avoid recipe failures,
    particularly where comparing multiple input models with differing spatial
    coordinates.
    """
    # Check if cube is spatial.
    if not is_spatialdim(cube):
        # Don't modify non-spatial cubes.
        return

    # Get spatial coords and dimension index.
    y_name, x_name = get_cube_yxcoordname(cube)
    ny = get_cube_coordindex(cube, y_name)
    nx = get_cube_coordindex(cube, x_name)

    # Remove spatial coords bounds if erroneous values detected.
    # Aims to catch some errors in input coord bounds by setting
    # invalid threshold of 10000.0
    if cube.coord(x_name).has_bounds() and cube.coord(y_name).has_bounds():
        bx_max = np.max(np.abs(cube.coord(x_name).bounds))
        by_max = np.max(np.abs(cube.coord(y_name).bounds))
        if bx_max > 10000.0 or by_max > 10000.0:
            cube.coord(x_name).bounds = None
            cube.coord(y_name).bounds = None

    # Translate [grid_latitude, grid_longitude] to an unrotated 1-d DimCoord
    # [latitude, longitude] for instances where rotated_pole=90.0
    if "grid_latitude" in [coord.name() for coord in cube.coords(dim_coords=True)]:
        coord_system = cube.coord("grid_latitude").coord_system
        pole_lat = getattr(coord_system, "grid_north_pole_latitude", None)
        if pole_lat == 90.0:
            lats = cube.coord("grid_latitude").points
            lons = cube.coord("grid_longitude").points

            cube.remove_coord("grid_latitude")
            cube.add_dim_coord(
                iris.coords.DimCoord(
                    lats,
                    standard_name="latitude",
                    var_name="latitude",
                    units="degrees",
                    coord_system=iris.coord_systems.GeogCS(6371229.0),
                ),
                ny,
            )
            y_name = "latitude"
            cube.remove_coord("grid_longitude")
            cube.add_dim_coord(
                iris.coords.DimCoord(
                    lons,
                    standard_name="longitude",
                    var_name="longitude",
                    units="degrees",
                    coord_system=iris.coord_systems.GeogCS(6371229.0),
                ),
                nx,
            )
            x_name = "longitude"

    # Create additional AuxCoord [grid_latitude, grid_longitude] with
    # rotated pole attributes for cases with [lat, lon] inputs
    if y_name in ["latitude"] and cube.coord(y_name).units in [
        "degrees",
        "degrees_north",
        "degrees_south",
    ]:
        # Add grid_latitude AuxCoord
        if "grid_latitude" not in [
            coord.name() for coord in cube.coords(dim_coords=False)
        ]:
            cube.add_aux_coord(
                iris.coords.AuxCoord(
                    cube.coord(y_name).points,
                    var_name="grid_latitude",
                    units="degrees",
                ),
                ny,
            )
        # Ensure input latitude DimCoord has CoordSystem
        # This attribute is sometimes lost on iris.save
        if not cube.coord(y_name).coord_system:
            cube.coord(y_name).coord_system = iris.coord_systems.GeogCS(6371229.0)

    if x_name in ["longitude"] and cube.coord(x_name).units in [
        "degrees",
        "degrees_west",
        "degrees_east",
    ]:
        # Add grid_longitude AuxCoord
        if "grid_longitude" not in [
            coord.name() for coord in cube.coords(dim_coords=False)
        ]:
            cube.add_aux_coord(
                iris.coords.AuxCoord(
                    cube.coord(x_name).points,
                    var_name="grid_longitude",
                    units="degrees",
                ),
                nx,
            )

        # Ensure input longitude DimCoord has CoordSystem
        # This attribute is sometimes lost on iris.save
        if not cube.coord(x_name).coord_system:
            cube.coord(x_name).coord_system = iris.coord_systems.GeogCS(6371229.0)


def _fix_pressure_coord_callback(cube: iris.cube.Cube):
    """Rename pressure coordinate to "pressure" if it exists and ensure hPa units.

    This problem was raised because the AIFS model data from ECMWF
    defines the pressure coordinate with the name "pressure_level" rather
    than compliant CF coordinate names.

    Additionally, set the units of pressure to be hPa to be consistent with the UM,
    and approach the coordinates in a unified way.
    """
    for coord in cube.dim_coords:
        if coord.name() in ["pressure_level", "pressure_levels"]:
            coord.rename("pressure")

        if coord.name() == "pressure" and str(cube.coord("pressure").units) != "hPa":
            cube.coord("pressure").convert_units("hPa")


def _fix_um_radtime(cube: iris.cube.Cube):
    """Move radiation diagnostics from timestamps which are output N minutes or seconds past every hour.

    This callback does not have any effect for output diagnostics with
    timestamps exactly 00 or 30 minutes past the hour. Only radiation
    diagnostics are checked.
    Note this callback does not interpolate the data in time, only adjust
    timestamps to sit on the hour to enable time-to-time difference plotting
    with models which may output radiation data on the hour.
    """
    try:
        if cube.attributes["STASH"] in [
            "m01s01i207",
            "m01s01i208",
            "m01s02i205",
            "m01s02i201",
            "m01s01i207",
            "m01s02i207",
            "m01s01i235",
        ]:
            time_coord = cube.coord("time")

            # Convert time points to datetime objects
            time_unit = time_coord.units
            time_points = time_unit.num2date(time_coord.points)
            # Skip if times don't need fixing.
            if time_points[0].minute == 0 and time_points[0].second == 0:
                return
            if time_points[0].minute == 30 and time_points[0].second == 0:
                return

            # Subtract time difference from the hour from each time point
            n_minute = time_points[0].minute
            n_second = time_points[0].second
            # If times closer to next hour, compute difference to add on to following hour
            if n_minute > 30:
                n_minute = n_minute - 60
            # Compute new diagnostic time stamp
            new_time_points = (
                time_points
                - datetime.timedelta(minutes=n_minute)
                - datetime.timedelta(seconds=n_second)
            )

            # Convert back to numeric values using the original time unit.
            new_time_values = time_unit.date2num(new_time_points)

            # Replace the time coordinate with updated values.
            time_coord.points = new_time_values

            # Recompute forecast_period with corrected values.
            if cube.coord("forecast_period"):
                fcst_prd_points = cube.coord("forecast_period").points
                new_fcst_points = (
                    time_unit.num2date(fcst_prd_points)
                    - datetime.timedelta(minutes=n_minute)
                    - datetime.timedelta(seconds=n_second)
                )
                cube.coord("forecast_period").points = time_unit.date2num(
                    new_fcst_points
                )
    except KeyError:
        pass


def _fix_cell_methods(cube: iris.cube.Cube):
    """To fix the assumed cell_methods in accumulation STASH from UM.

    Lightning (m01s21i104), rainfall amount (m01s04i201, m01s05i201) and snowfall amount
    (m01s04i202, m01s05i202) in UM is being output as a time accumulation,
    over each hour (TAcc1hr), but input cubes show cell_methods as "mean".
    For UM and LFRic inputs to be compatible, we assume accumulated cell_methods are
    "sum". This callback changes "mean" cube attribute cell_method to "sum",
    enabling the cell_method constraint on reading to select correct input.
    """
    # Shift "mean" cell_method to "sum" for selected UM inputs.
    if cube.attributes.get("STASH") in [
        "m01s21i104",
        "m01s04i201",
        "m01s04i202",
        "m01s05i201",
        "m01s05i202",
    ] and {cm.method for cm in cube.cell_methods} == {"mean"}:
        # Retrieve interval and any comment information.
        for cell_method in cube.cell_methods:
            interval_str = cell_method.intervals
            comment_str = cell_method.comments

        # Remove input aggregation method.
        cube.cell_methods = ()

        # Replace "mean" with "sum" cell_method to indicate aggregation.
        cube.add_cell_method(
            iris.coords.CellMethod(
                method="sum",
                coords="time",
                intervals=interval_str,
                comments=comment_str,
            )
        )


def _convert_cube_units_callback(cube: iris.cube.Cube):
    """Adjust diagnostic units for specific variables.

    Some precipitation diagnostics are output with unit kg m-2 s-1 and are
    converted here to mm hr-1.

    Visibility diagnostics are converted here from m to km to improve output
    formatting.
    """
    # Convert precipitation diagnostic units if required.
    varnames = filter(None, [cube.long_name, cube.standard_name, cube.var_name])
    if any("surface_microphysical" in name for name in varnames):
        if cube.units == "kg m-2 s-1":
            _log_once(
                "Converting precipitation rate units from kg m-2 s-1 to mm hr-1",
                level=logging.DEBUG,
            )
            # Convert from kg m-2 s-1 to mm s-1 assuming 1kg water = 1l water = 1dm^3 water.
            # This is a 1:1 conversion, so we just change the units.
            cube.units = "mm s-1"
            # Convert the units to per hour.
            cube.convert_units("mm hr-1")
        elif cube.units == "kg m-2":
            _log_once(
                "Converting precipitation amount units from kg m-2 to mm",
                level=logging.DEBUG,
            )
            # Convert from kg m-2 to mm assuming 1kg water = 1l water = 1dm^3 water.
            # This is a 1:1 conversion, so we just change the units.
            cube.units = "mm"

    # Convert visibility diagnostic units if required.
    varnames = filter(None, [cube.long_name, cube.standard_name, cube.var_name])
    if any("visibility" in name for name in varnames) and cube.units == "m":
        if cube.var_name == "visibility_belfort_2m":
            # Cardington Belfort values are already in km despite their metadata.
            cube.units = "km"
        else:
            _log_once("Converting visibility units m to km.", level=logging.DEBUG)
            cube.convert_units("km")

    # The UM surface net shortwave flux (m01s01i202) lacks units in the data.
    if cube.long_name == "surface_net_shortwave_flux" and cube.units.is_unknown():
        cube.units = "W m-2"

    return cube


def _gpm_normalise_callback(cube: iris.cube.Cube):
    """Normalise attributes that prevents GPM rainfall cubes from merging."""
    # Remove unwanted attributes here that could prevent merging of
    # cubes with differing attribute values.
    cube.attributes.pop("Conventions", None)


def _fix_lfric_cloud_base_altitude(cube: iris.cube.Cube):
    """Mask cloud_base_altitude diagnostic in regions with no cloud."""
    varnames = filter(None, [cube.long_name, cube.standard_name, cube.var_name])
    if any("cloud_base_altitude" in name for name in varnames):
        # Mask cube where set > 144kft to catch default 144.35695538058164
        cube.data = dask.array.ma.masked_greater(cube.core_data(), 144.0)


def _compute_winds(
    cubes: iris.cube.CubeList,
    constraint: iris.Constraint | ConstraintCombination | None = None,
):
    """To compute wind_speed from vector components if not available as diagnostic.

    Diagnostics of wind are also not always consistent between the UM
    and LFRic. Here, winds from the UM are adjusted to make them
    consistent with LFRic.
    """
    # Check whether we have components of the wind identified by varname
    # but not the wind speed and calculate it if it is missing. Note that
    # this will be biased low in general because the components will mostly
    # be time averages. For simplicity, we do this only if there is just one
    # cube of a component. A more complicated approach would be to consider
    # the cell methods, but it may not be warranted.
    #
    # A check on UM STASH attributes is also conducted to adjust directions.

    if constraint is None:
        return cubes
    filter_windspeed = None
    for constr in _flatten_combined_constraint(constraint):
        filter_windspeed = getattr(constr, "varname", None)
        if filter_windspeed:
            constraint = constr
            break

    u_constr = iris.Constraint("eastward_wind_at_10m")
    v_constr = iris.Constraint("northward_wind_at_10m")
    sp_constr = iris.Constraint("wind_speed_at_10m")

    try:
        if (
            cubes.extract(u_constr)
            and cubes.extract(v_constr)
            and not cubes.extract(sp_constr)
        ):
            if "wind_speed_at_10m" in constraint.varname:
                _add_wind_speed_um(cubes)
            # Convert winds in the UM to be relative to true east and true north.
            _convert_wind_true_dirn_um(cubes)
    except (KeyError, AttributeError):
        pass

    if filter_windspeed:
        filter_windspeed_constraint = iris.Constraint(
            cube_func=lambda cube: (
                cube.long_name in filter_windspeed
                or cube.standard_name in filter_windspeed
                or cube.var_name in filter_windspeed
            )
        )
        cubes = cubes.extract(filter_windspeed_constraint)
    return cubes


def _flatten_combined_constraint(
    con: iris.Constraint | ConstraintCombination,
) -> Iterator[iris.Constraint]:
    # yields constraints of a possibly nested constraint combination
    if isinstance(con, ConstraintCombination):
        yield from _flatten_combined_constraint(con.lhs)
        yield from _flatten_combined_constraint(con.rhs)
    else:
        yield con


def _add_wind_speed_um(cubes: iris.cube.CubeList):
    """Add windspeeds to cubes from components."""
    u_wind = cubes.extract_cube(iris.Constraint("eastward_wind_at_10m"))
    v_wind = cubes.extract_cube(iris.Constraint("northward_wind_at_10m"))
    wspd10 = (u_wind**2 + v_wind**2) ** 0.5
    wspd10.attributes["STASH"] = "m01s03i227"
    wspd10.standard_name = "wind_speed"
    wspd10.long_name = "wind_speed_at_10m"
    wspd10.units = "m s-1"
    cubes.append(wspd10)


def _convert_wind_true_dirn_um(cubes: iris.cube.CubeList):
    """To convert winds to true directions.

    Convert from the components relative to the grid to true directions.
    This functionality only handles the simplest case.
    Constrains using STASH code only to ensure applied to UM outputs only.
    """
    u_grids = cubes.extract(iris.AttributeConstraint(STASH="m01s03i225"))
    v_grids = cubes.extract(iris.AttributeConstraint(STASH="m01s03i226"))
    for u, v in zip(u_grids, v_grids, strict=True):
        true_u, true_v = rotate_winds(u, v, iris.coord_systems.GeogCS(6371229.0))
        u.data = true_u.core_data()
        v.data = true_v.core_data()


def _normalise_var0_varname(cube: iris.cube.Cube):
    """Fix varnames for consistency to allow merging.

    Some model data netCDF sometimes have a coordinate name end in
    "_0" etc, where duplicate coordinates of same name are defined but
    with different attributes. This can be inconsistently managed in
    different model inputs and can cause cubes to fail to merge.
    """
    for coord in cube.coords():
        if coord.var_name and coord.var_name.endswith("_0"):
            coord.var_name = coord.var_name.removesuffix("_0")
        if coord.var_name and coord.var_name.endswith("_1"):
            coord.var_name = coord.var_name.removesuffix("_1")
        if coord.var_name and coord.var_name.endswith("_2"):
            coord.var_name = coord.var_name.removesuffix("_2")
        if coord.var_name and coord.var_name.endswith("_3"):
            coord.var_name = coord.var_name.removesuffix("_3")

    if cube.var_name and cube.var_name.endswith("_0"):
        cube.var_name = cube.var_name.removesuffix("_0")


def _proleptic_gregorian_fix(cube: iris.cube.Cube):
    """Convert the calendars of time units to use a standard calendar."""
    try:
        time_coord = cube.coord("time")
        if time_coord.units.calendar == "proleptic_gregorian":
            logger.debug(
                "Changing proleptic Gregorian calendar to standard calendar for %s",
                repr(time_coord.units),
            )
            time_coord.units = time_coord.units.change_calendar("standard")
    except iris.exceptions.CoordinateNotFoundError:
        pass


def _lfric_time_callback(cube: iris.cube.Cube):
    """Fix time coordinate metadata if missing dimensions.

    Some model data does not contain forecast_reference_time or forecast_period as
    expected coordinates, and so we cannot aggregate over case studies without this
    metadata. This callback fixes these issues.

    This callback also ensures all time coordinates are referenced as hours since
    1970-01-01 00:00:00 for consistency across different model inputs.

    Notes
    -----
    Some parts of the code have been adapted from Paul Earnshaw's scripts.
    """
    # Construct forecast_reference time if it doesn't exist.
    try:
        tcoord = cube.coord("time")
        # Set time coordinate to common basis "hours since 1970"
        try:
            tcoord.convert_units("hours since 1970-01-01 00:00:00")
        except ValueError:
            logger.warning("Unrecognised base time unit: %s", tcoord.units)

        if not cube.coords("forecast_reference_time"):
            try:
                init_time = datetime.datetime.fromisoformat(
                    tcoord.attributes["time_origin"]
                )
                frt_point = tcoord.units.date2num(init_time)
                frt_coord = iris.coords.AuxCoord(
                    frt_point,
                    units=tcoord.units,
                    standard_name="forecast_reference_time",
                    long_name="forecast_reference_time",
                )
                cube.add_aux_coord(frt_coord)
            except KeyError:
                logger.warning(
                    "Cannot find forecast_reference_time, but no `time_origin` attribute to construct it from."
                )

        # Construct forecast_period axis (forecast lead time) if it doesn't exist.
        if not cube.coords("forecast_period"):
            try:
                # Create array of forecast lead times.
                init_coord = cube.coord("forecast_reference_time")
                init_time_points_in_tcoord_units = tcoord.units.date2num(
                    init_coord.units.num2date(init_coord.points)
                )
                lead_times = tcoord.points - init_time_points_in_tcoord_units

                # Get unit for lead time from time coordinate's unit.
                # Convert all lead time to hours for consistency between models.
                if "seconds" in str(tcoord.units):
                    lead_times = lead_times / 3600.0
                    units = "hours"
                elif "hours" in str(tcoord.units):
                    units = "hours"
                else:
                    raise ValueError(f"Unrecognised base time unit: {tcoord.units}")

                # Create lead time coordinate.
                lead_time_coord = iris.coords.AuxCoord(
                    lead_times,
                    standard_name="forecast_period",
                    long_name="forecast_period",
                    units=units,
                )

                # Associate lead time coordinate with time dimension.
                cube.add_aux_coord(lead_time_coord, cube.coord_dims("time"))
            except iris.exceptions.CoordinateNotFoundError:
                logger.warning(
                    "Cube does not have both time and forecast_reference_time coordinate, so cannot construct forecast_period"
                )
    except iris.exceptions.CoordinateNotFoundError:
        logger.warning("No time coordinate on cube.")


def _lfric_forecast_period_callback(cube: iris.cube.Cube):
    """Check forecast_period name and units."""
    try:
        coord = cube.coord("forecast_period")
        if coord.units != "hours":
            cube.coord("forecast_period").convert_units("hours")
        if not coord.standard_name:
            coord.standard_name = "forecast_period"
    except iris.exceptions.CoordinateNotFoundError:
        pass


def _fix_no_time_coords_callback(cube: iris.cube.Cube):
    """Add dummy time coord to process cubes that don't have sequence coord."""
    # Only add if time coordinate does not exist.
    if not cube.coords("time"):
        cube.add_aux_coord(
            iris.coords.DimCoord(
                0, standard_name="time", units="hours since 0001-01-01 00:00:00"
            )
        )

        if not cube.coords("forecast_period"):
            cube.add_aux_coord(
                iris.coords.AuxCoord(
                    cube.coord("time").points,
                    standard_name="forecast_period",
                    long_name="forecast_period",
                    units="",
                )
            )

    return cube


def _normalise_longname(cube: iris.cube.Cube):
    """Fix plev variable names to standard names."""
    if cube.coords("pressure"):
        if cube.name() == "x_wind":
            cube.long_name = "zonal_wind_at_pressure_levels"
        if cube.name() == "y_wind":
            cube.long_name = "meridional_wind_at_pressure_levels"
        if cube.name() == "air_temperature":
            cube.long_name = "temperature_at_pressure_levels"
        if cube.name() == "specific_humidity":
            cube.long_name = (
                "vapour_specific_humidity_at_pressure_levels_for_climate_averaging"
            )
    else:
        if cube.name() == "x_wind" and cube.var_name == "u_wind_at_10m":
            cube.long_name = "eastward_wind_at_10m"
        if cube.name() == "y_wind" and cube.var_name == "v_wind_at_10m":
            cube.long_name = "northward_wind_at_10m"


def _check_combine_point_observations(cubes: iris.cube.CubeList):
    """Enable cubes containing different point observation sources to be concatenated."""
    nstation = 0
    for cube in cubes:
        if "station" in [coord.name() for coord in cube.coords(dim_coords=True)]:
            if "obs_source" in [coord.name() for coord in cube.coords()]:
                cube.remove_coord("obs_source")
            cube.coord("station").points = cube.coord("station").points + nstation
            nstation = nstation + len(cube.coord("station").points)

    return cubes
