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

"""
Common operator functionality used across CSET.

Functions below should only be added if it is not suitable as a standalone
operator, and will be used across multiple operators.
"""

import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

import iris
import iris.coords
import iris.cube
import iris.exceptions
import iris.util
import numpy as np
from iris.cube import Cube, CubeList
from iris.exceptions import CoordinateNotFoundError
from iris.time import PartialDateTime

from CSET._common import iter_maybe

logger = logging.getLogger(__name__)


def pdt_fromisoformat(
    datestring,
) -> tuple[iris.time.PartialDateTime, timedelta | None]:
    """Generate PartialDateTime object.

    Function that takes an ISO 8601 date string and returns a PartialDateTime object.

    Arguments
    ---------
    datestring: str
        ISO 8601 date.

    Returns
    -------
    time_object: iris.time.PartialDateTime
    """

    def make_offset(sign, value) -> timedelta:
        if len(value) not in [2, 4, 5]:
            raise ValueError(f'expected "hh", "hhmm", or "hh:mm", got {value}')

        hours = int(value[:2])
        minutes = 0
        if len(value) in [4, 5]:
            minutes = int(value[-2:])
        return timedelta(hours=sign * hours, minutes=sign * minutes)

    # Remove the microseconds coord due to no support in PartialDateTime
    datestring = re.sub(r"\.\d+", "", datestring)

    datetime_split = datestring.split("T")
    date = datetime_split[0]
    if len(datetime_split) == 1:
        time = ""
    elif len(datetime_split) == 2:
        time = datetime_split[1]
    else:
        raise ValueError("datesting in an unexpected format")

    offset = None
    time_split = time.split("+")
    if len(time_split) == 2:
        time = time_split[0]
        offset = make_offset(1, time_split[1])
    else:
        time_split = time.split("-")
        if len(time_split) == 2:
            time = time_split[0]
            offset = make_offset(-1, time_split[1])
        else:
            offset = None

    if re.fullmatch(r"\d{8}", date):
        date = f"{date[0:4]}-{date[4:6]}-{date[6:8]}"
    elif re.fullmatch(r"\d{6}", date):
        date = f"{date[0:4]}-{date[4:6]}"

    if len(date) < 7:
        raise ValueError(f"Invalid datestring: {datestring}, must be at least YYYY-MM")

    # Returning a PartialDateTime for the special case of string form "YYYY-MM"
    if re.fullmatch(r"\d{4}-\d{2}", date):
        pdt = PartialDateTime(
            year=int(date[0:4]),
            month=int(date[5:7]),
            day=None,
            hour=None,
            minute=None,
            second=None,
        )
        return pdt, offset

    year = int(date[0:4])
    month = int(date[5:7])
    day = int(date[8:10])

    kwargs = {
        "year": year,
        "month": month,
        "day": day,
        "hour": 0,
        "minute": 0,
        "second": 0,
    }

    # Normalise the time parts into standard format
    if re.fullmatch(r"\d{4}", time):
        time = f"{time[0:2]}:{time[2:4]}"
    if re.fullmatch(r"\d{6}", time):
        time = f"{time[0:2]}:{time[2:4]}:{time[4:6]}"

    if len(time) >= 2:
        kwargs["hour"] = int(time[0:2])
    if len(time) >= 5:
        kwargs["minute"] = int(time[3:5])
    if len(time) >= 8:
        kwargs["second"] = int(time[6:8])

    pdt = PartialDateTime(**kwargs)

    return pdt, offset


def get_cube_yxcoordname(cube: iris.cube.Cube) -> tuple[str, str]:
    """
    Return horizontal dimension coordinate name(s) from a given cube.

    Arguments
    ---------

    cube: iris.cube.Cube
        An iris cube which will be checked to see if it contains coordinate
        names that match a pre-defined list of acceptable horizontal
        dimension coordinate names.

    Returns
    -------
    (y_coord, x_coord)
        A tuple containing the horizontal coordinate name for latitude and longitude respectively
        found within the cube.

    Raises
    ------
    ValueError
        If a unique y/x horizontal coordinate cannot be found.
    """
    # Acceptable horizontal coordinate names.
    X_COORD_NAMES = ["longitude", "grid_longitude", "projection_x_coordinate", "x"]
    Y_COORD_NAMES = ["latitude", "grid_latitude", "projection_y_coordinate", "y"]

    # Get a list of dimension coordinate names for the cube
    dim_coord_names = [coord.name() for coord in cube.coords(dim_coords=True)]
    coord_names = [coord.name() for coord in cube.coords()]

    # Check which x-coordinate we have, if any
    x_coords = [coord for coord in coord_names if coord in X_COORD_NAMES]
    if len(x_coords) != 1:
        x_coords = [coord for coord in dim_coord_names if coord in X_COORD_NAMES]
        if len(x_coords) != 1:
            raise ValueError("Could not identify a unique x-coordinate in cube")

    # Check which y-coordinate we have, if any
    y_coords = [coord for coord in coord_names if coord in Y_COORD_NAMES]
    if len(y_coords) != 1:
        y_coords = [coord for coord in dim_coord_names if coord in Y_COORD_NAMES]
        if len(y_coords) != 1:
            raise ValueError("Could not identify a unique y-coordinate in cube")

    return (y_coords[0], x_coords[0])


def get_xy_coords(cube: iris.cube.Cube) -> tuple[iris.coords.Coord, iris.coords.Coord]:
    """Return (x, y) coords, preferring dim coords and falling back to aux coords."""
    try:
        x = cube.coord(axis="X", dim_coords=True)
        y = cube.coord(axis="Y", dim_coords=True)
    except CoordinateNotFoundError:
        x = cube.coord(axis="X", dim_coords=False)
        y = cube.coord(axis="Y", dim_coords=False)
    return x, y


def get_cube_coordindex(cube: iris.cube.Cube, coord_name) -> int:
    """
    Return coordinate dimension for a named coordinate from a given cube.

    Arguments
    ---------

    cube: iris.cube.Cube
        An iris cube which will be checked to see if it contains coordinate
        names that match a pre-defined list of acceptable horizontal
        coordinate names.

    coord_name: str
        A cube dimension name

    Returns
    -------
    coord_index
        An integer specifying where in the cube dimension list a specified coordinate name is found.

    Raises
    ------
    ValueError
        If a specified dimension coordinate cannot be found.
    """
    # Get a list of dimension coordinate names for the cube
    coord_names = [coord.name() for coord in cube.coords(dim_coords=True)]

    # Check if requested dimension is found in cube and get index
    if coord_name in coord_names:
        coord_index = cube.coord_dims(coord_name)[0]
    else:
        raise ValueError("Could not find requested dimension %s", coord_name)

    return coord_index


def is_spatialdim(cube: iris.cube.Cube) -> bool:
    """Determine whether a cube is has two spatial dimension coordinates.

    If cube has both spatial dims, it will contain two unique coordinates
    that explain space (latitude and longitude). The coordinates have to
    be iterable/contain usable dimension data, as cubes may contain these
    coordinates as scalar dimensions after being collapsed.

    Arguments
    ---------
    cube: iris.cube.Cube
        An iris cube which will be checked to see if it contains coordinate
        names that match a pre-defined list of acceptable coordinate names.

    Returns
    -------
    bool
        If true, then the cube has a spatial projection and thus can be plotted
        as a map.
    """
    # Acceptable horizontal coordinate names.
    X_COORD_NAMES = ["longitude", "grid_longitude", "projection_x_coordinate", "x"]
    Y_COORD_NAMES = ["latitude", "grid_latitude", "projection_y_coordinate", "y"]

    # Get a list of coordinate names for the cube
    coord_names = [coord.name() for coord in cube.dim_coords]
    x_coords = [coord for coord in coord_names if coord in X_COORD_NAMES]
    y_coords = [coord for coord in coord_names if coord in Y_COORD_NAMES]

    # If there is one coordinate for both x and y direction return True.
    return len(x_coords) == 1 and len(y_coords) == 1


def is_coorddim(cube: iris.cube.Cube, coord_name) -> bool:
    """Determine whether a cube has specified dimension coordinates.

    Arguments
    ---------
    cube: iris.cube.Cube
        An iris cube which will be checked to see if it contains coordinate
        names that match a pre-defined list of acceptable coordinate names.

    coord_name: str
        A cube dimension name

    Returns
    -------
    bool
        If true, then the cube has a spatial projection and thus can be plotted
        as a map.
    """
    # Get a list of dimension coordinate names for the cube
    coord_names = [coord.name() for coord in cube.coords(dim_coords=True)]

    # Check if requested dimension is found in cube and get index
    return coord_name in coord_names


def is_transect(cube: iris.cube.Cube) -> bool:
    """Determine whether a cube is a transect.

    If cube is a transect, it will contain only one spatial (map) coordinate,
    and one vertical coordinate (either pressure or model level).

    Arguments
    ---------
    cube: iris.cube.Cube
        An iris cube which will be checked to see if it contains coordinate
        names that match a pre-defined list of acceptable coordinate names.

    Returns
    -------
    bool
        If true, then the cube is a transect that contains one spatial (map)
        coordinate and one vertical coordinate.
    """
    # Acceptable spatial (map) coordinate names.
    SPATIAL_MAP_COORD_NAMES = [
        "longitude",
        "grid_longitude",
        "projection_x_coordinate",
        "x",
        "latitude",
        "grid_latitude",
        "projection_y_coordinate",
        "y",
        "distance",
    ]

    # Acceptable vertical coordinate names
    VERTICAL_COORD_NAMES = ["pressure", "model_level_number", "level_height"]

    # Get a list of coordinate names for the cube
    coord_names = [coord.name() for coord in cube.coords(dim_coords=True)]

    # Check which spatial coordinates we have.
    spatial_coords = [
        coord for coord in coord_names if coord in SPATIAL_MAP_COORD_NAMES
    ]
    if len(spatial_coords) != 1:
        return False

    # Check which vertical coordinates we have.
    vertical_coords = [coord for coord in coord_names if coord in VERTICAL_COORD_NAMES]
    if len(vertical_coords) != 1:  # noqa: SIM103 Clearer to keep separate.
        return False

    # Passed criteria so return True
    return True


def check_stamp_coordinate(cube: iris.cube.Cube) -> str:
    """
    Return stamp dimension coordinate name from a given cube, if exists.

    If cube contains a valid stamp coordinate as a dimension coordinate,
    function will return name of the stamp coordinate.

    Arguments
    ---------
    cube: iris.cube.Cube
        An iris cube which will be checked to see if it contains coordinate
        names that match a pre-defined list of acceptable coordinate names.

    Returns
    -------
    str
        If available, then return name of stamp coordinate.
        Defaults to "realization" if alternative stamp coordinate not found.
    """
    # Acceptable stamp coordinate names
    STAMP_COORD_NAMES = ["realization", "member", "sample", "pseudo_level"]

    # Check which dimension coordinates we have.
    dim_coord_names = [coord.name() for coord in cube.coords(dim_coords=True)]

    # Check if any acceptable stamp coordinates are cube dimensions.
    stamp_coords = [coord for coord in dim_coord_names if coord in STAMP_COORD_NAMES]
    if len(stamp_coords) == 1:
        stamp_coordinate = stamp_coords[0]
    else:
        stamp_coordinate = "realization"

    return stamp_coordinate


def fully_equalise_attributes(cubes: iris.cube.CubeList):
    """Remove any unique attributes between cubes or coordinates in place."""
    # Equalise cube attributes.
    removed = iris.util.equalise_attributes(cubes)
    logger.debug("Removed attributes from cube: %s", removed)

    # Equalise coordinate attributes.
    coord_sets = [{coord.name() for coord in cube.coords()} for cube in cubes]

    all_coords = set.union(*coord_sets)
    coords_to_equalise = set.intersection(*coord_sets)
    coords_to_remove = set.difference(all_coords, coords_to_equalise)

    logger.debug("All coordinates: %s", all_coords)
    logger.debug("Coordinates to remove: %s", coords_to_remove)
    logger.debug("Coordinates to equalise: %s", coords_to_equalise)

    for coord in coords_to_remove:
        for cube in cubes:
            try:
                cube.remove_coord(coord)
                logger.debug("Removed coordinate %s from %s cube.", coord, cube.name())
            except iris.exceptions.CoordinateNotFoundError:
                pass

    for coord in coords_to_equalise:
        removed = iris.util.equalise_attributes([cube.coord(coord) for cube in cubes])
        logger.debug("Removed attributes from coordinate %s: %s", coord, removed)

    return cubes


def slice_over_maybe(cube: iris.cube.Cube, coord_name, index):
    """Test slicing over cube if exists.

    Return None if not existing.

    Arguments
    ---------
    cube: iris.cube.Cube
        An iris cube which will be checked to see if it can be sliced over
        given coordinate.
    coord_name: coord
        An iris coordinate over which to slice cube.
    index:
        Coordinate index value to extract

    Returns
    -------
    cube_slice: iris.cube.Cube
        A slice of iris cube, if available to slice.
    """
    if cube is None:
        return None

    # Check if coord exists as dimension coordinate
    if not is_coorddim(cube, coord_name):
        return cube

    # Use iris to find which axis the dimension coordinate corresponds to
    dim = cube.coord_dims(coord_name)[0]

    # Create list of slices for each dimension
    slices = [slice(None)] * cube.ndim

    # Only replace the slice for the dim to be extracted
    slices[dim] = index

    return cube[tuple(slices)]


def is_time_aggregatable(cube: iris.cube.Cube) -> bool:
    """Determine whether a cube can be aggregated in time.

    If a cube is aggregatable it will contain both a 'forecast_reference_time'
    and 'forecast_period' coordinate as dimension or scalar coordinates.

    Arguments
    ---------
    cube: iris.cube.Cube
        An iris cube which will be checked to see if it is aggregatable based
        on a set of pre-defined dimensional time coordinates:
        'forecast_period' and 'forecast_reference_time'.

    Returns
    -------
    bool
        If true, then the cube is aggregatable and contains dimensional
        coordinates including both 'forecast_reference_time' and
        'forecast_period'.
    """
    # Acceptable time coordinate names for aggregatable cube.
    TEMPORAL_COORD_NAMES = ["forecast_period", "forecast_reference_time"]

    def strictly_monotonic(coord: iris.coords.Coord) -> bool:
        """Return whether a coord is strictly monotonic, catching errors."""
        try:
            return coord.is_monotonic()
        except iris.exceptions.CoordinateMultiDimError:
            return False

    # Strictly monotonic coordinate names for the cube.
    coord_names = [coord.name() for coord in cube.coords() if strictly_monotonic(coord)]

    # Check which temporal coordinates we have.
    temporal_coords = [coord for coord in coord_names if coord in TEMPORAL_COORD_NAMES]
    # Return whether both coordinates are in the temporal coordinates.
    return len(temporal_coords) == 2


def check_single_cube(cube: iris.cube.Cube | iris.cube.CubeList) -> iris.cube.Cube:
    """Ensure a single cube is given.

    If a CubeList of length one is given that the contained cube is returned,
    otherwise an error is raised.

    Parameters
    ----------
    cube: Cube | CubeList
        The cube to check.

    Returns
    -------
    cube: Cube
        The checked cube.

    Raises
    ------
    TypeError
        If the input cube is not a Cube or CubeList of a single Cube.
    """
    if isinstance(cube, iris.cube.Cube):
        return cube
    if isinstance(cube, iris.cube.CubeList):
        if len(cube) == 1:
            return cube[0]
        else:
            raise ValueError("CubeList did not contain a single cube.", cube)
    raise TypeError(
        "check_single_cube requires a Cube or CubeList of a single cube.", cube
    )


def check_sequence_coordinate(cubes, sequence_coordinate):
    # If several histograms are plotted with time as sequence_coordinate for the
    # time slider option.
    for cube in iter_maybe(cubes):
        try:
            cube.coord(sequence_coordinate)
        except iris.exceptions.CoordinateNotFoundError as err:
            raise ValueError(
                f"Cube must have a {sequence_coordinate} coordinate."
            ) from err


def get_num_models(cube: iris.cube.Cube | iris.cube.CubeList) -> int:
    """Return number of models based on cube attributes."""
    model_names = {cb.attributes.get("model_name") for cb in iter_maybe(cube)}

    if not model_names:
        logger.debug("Missing model names. Will assume single model.")
        return 1
    else:
        return len(model_names)


def validate_cube_shape(
    cube: iris.cube.Cube | iris.cube.CubeList, num_models: int
) -> None:
    """Check all cubes have a model name."""
    if isinstance(cube, iris.cube.CubeList) and len(cube) != num_models:
        raise ValueError(
            f"The number of model names ({num_models}) should equal the number "
            f"of cubes ({len(cube)})."
        )


def validate_cubes_coords(
    cubes: iris.cube.CubeList, coords: list[iris.coords.Coord]
) -> None:
    """Check same number of cubes as sequence coordinate for zip functions."""
    if len(cubes) != len(coords):
        raise ValueError(
            f"The number of CubeList entries ({len(cubes)}) should equal the number "
            f"of sequence coordinates ({len(coords)})."
            f"Check that number of time entries in input data are consistent if "
            f"performing time-averaging steps prior to plotting outputs."
        )


def check_if_cylc_workflow() -> Path | None:
    """Determine if we are running in a Cylc workflow.

    If running in a Cylc workflow, the ROSE_DATAC environment variable
    will be set.

    Returns
    -------
    Path | None:
        If ROSE_DATAC is set, and the path exists, return a Path object
        containing the path. Otherwise, return None.
    """
    # Standard location of ROSE_DATAC data dir in CSET.
    try:
        dataloc = Path(os.environ["ROSE_DATAC"])
        if dataloc.exists():
            return dataloc
    except KeyError:
        pass

    # If ROSE_DATAC unset or its path does not exist, return None
    return None


def calc_array_stats(
    array: np.ndarray | np.ma.MaskedArray,
) -> tuple[float, float, float]:
    """Calculate the min, max, and mean of an array.

    NaNs/Masked data is ignored. If there is no valid data, all values are NaN.

    Returns
    -------
    stats:
        A tuple of (min, max, mean).
    """
    # If masked array, and non-masked array count is zero, set stats as np.nan
    if np.ma.isMaskedArray(array):
        if array.count() == 0:
            return np.nan, np.nan, np.nan
        array_min = array.min()
        array_max = array.max()
        array_mean = array.mean()
    else:
        array_min = np.nanmin(array)
        array_max = np.nanmax(array)
        array_mean = np.nanmean(array)
    return array_min, array_max, array_mean


def get_time_coord(cube: Cube | CubeList) -> str | None:
    """Return the time coordinate name or None if no time coordinate is found."""
    cube = cube[0] if isinstance(cube, CubeList) else cube
    for name in ("time", "hour", "forecast_period"):
        coords = cube.coords(name)
        if coords and len(coords[0].points) > 1:
            return name
    return None


def ensure_common_time_points(base: Cube, other: Cube):
    """If a time coordinate is present, raise if base and other don't have the same time points.

    If a forecast_reference_time coordinate is present, check each forecast reference time separately.
    """
    time_coord = get_time_coord(base)
    if not time_coord:
        return

    #    if base.coords("forecast_reference_time"):
    frt_coords = base.coords("forecast_reference_time")
    if frt_coords and frt_coords[0].shape[0] > 1:
        pairs = []
        for base_slice in base.slices_over("forecast_reference_time"):
            frt = base_slice.coord("forecast_reference_time").cell(0).point
            other_slice = other.extract(iris.Constraint(forecast_reference_time=frt))
            if other_slice is None:
                raise ValueError(f"Other cube has no forecast_reference_time {frt}.")
            pairs.append((base_slice, other_slice))
    else:
        pairs = [(base, other)]

    for base_cube, other_cube in pairs:
        shared_times = get_shared_times(
            base_cube, other_cube, time_coord
        )  # raises if no shared times
        n_base = len(base_cube.coord(time_coord).points)
        n_other = len(other_cube.coord(time_coord).points)
        if not len(shared_times) == n_base == n_other:
            raise ValueError("Base and other cubes have different time points.")


def get_shared_times(base: Cube, other: Cube, time_coord: str) -> set[int | datetime]:
    """Extract common time points from cubes to allow comparison."""
    # Get the name of the first non-scalar time coordinate.
    base_time_coord = base.coord(time_coord)
    other_time_coord = other.coord(time_coord)
    logger.debug("Base: %s\nOther: %s", base_time_coord, other_time_coord)
    if time_coord in ("hour", "forecast_period"):
        # We directly compare points when comparing coordinates with
        # non-absolute units, such as hour. We can't just check the units are
        # equal as iris automatically converts to datetime objects in the
        # comparison for certain coordinate names.
        base_times = base_time_coord.points
        other_times = other_time_coord.points
        shared_times = set.intersection(set(base_times), set(other_times))
    else:
        # Units don't match, so converting to datetimes for comparison.
        base_times = base_time_coord.units.num2date(base_time_coord.points)
        other_times = other_time_coord.units.num2date(other_time_coord.points)
        shared_times = set.intersection(set(base_times), set(other_times))

    logger.debug("Shared times: %s", shared_times)

    if not shared_times:
        raise ValueError("No common time points found!")
    return shared_times


def _sort_cube_into_base_and_other(cubes: CubeList) -> tuple[Cube, CubeList]:
    r"""Sorts cube into base and other models.

    Parameters
    ----------
    cubes: iris.cube.CubeList
        A CubeList of multiple cubes.  One base cube and other model cubes.

    Returns
    -------
    base: iris.cube.Cube
        The cube from the "analysis" or observed cube in the same format as the other model.
    others: iris.cube.CubeList
        The cube list of containing the cube(s) from the model in the same format as the base model.

    """
    base: Cube = cubes.extract_cube(iris.AttributeConstraint(cset_comparison_base=1))
    others: CubeList = cubes.extract(
        iris.Constraint(
            cube_func=lambda cube: "cset_comparison_base" not in cube.attributes
        )
    )

    return base, others


def split_base_and_other(cubes: CubeList):
    r"""Split the cube into base and other cubes.

    Split depends on whether there
    is an observed cube in the cubes.  If there is an observed cube,
    then 'base' is the observed cube, if not then 'base' is the comparison
    model cube.

    Parameters
    ----------
    cubes: iris.cube.CubeList
        Cubes to split into base and other cubes.

    Returns
    -------
    tuple
        A tuple containing a base cube, and other cube/cubelist.

    """
    obs_cube = [cb for cb in cubes if "observed" in (cb.long_name or "")]
    if obs_cube:
        if len(obs_cube) > 1:
            raise ValueError(
                f"Expected exactly one 'observed' cube, found {len(obs_cube)}"
            )
        base = obs_cube[0]
        others = CubeList(cb for cb in cubes if cb is not base)
        return base, others

    return _sort_cube_into_base_and_other(cubes)
