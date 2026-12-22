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

"""A module containing different implementations of CURV."""

import logging

import iris
import numpy as np

from CSET._common import iter_maybe
from CSET.operators._atmospheric_constants import Ra

logger = logging.getLogger(__name__)


def _lat_lon_identifier(
    original_lat: float | np.ndarray,
    original_lon: float | np.ndarray,
    distance: float | np.ndarray,
    bearing: float | np.ndarray,
):
    """Find the latitude and longitude of a set distance based on the great circle calculation.

    Parameters
    ----------
    original_lat: float | np.ndarray
        The latitude of the point to calculate the new point from.
    original_lon: float | np.ndarray
        The longitude of the point to calculate the new point from.
    distance: float | np.ndarray
        The distance between points.
    bearing: float | np.ndarray
        The direction in degrees of where the new point is located.

    Returns
    -------
    new_lat, new_lon: float | np.ndarray
        The new locations along the great circle distance.
    """
    # Convert latitude, longtiude, and bearings to radians.
    lat_rad = np.radians(original_lat)
    lon_rad = np.radians(original_lon)
    bearing_rad = np.radians(bearing)
    # Calculate the latitude and longitudes based on the great circle distance.
    new_lat = np.arcsin(
        np.sin(lat_rad) * np.cos(distance / Ra)
        + np.cos(lat_rad) * np.sin(distance / Ra) * np.cos(bearing_rad)
    )
    new_lon = lon_rad + np.arctan2(
        np.sin(bearing_rad) * np.sin(distance / Ra) * np.cos(lat_rad),
        np.cos(distance / Ra) - np.sin(lat_rad) * np.sin(new_lat),
    )

    new_lat = np.degrees(new_lat)
    new_lon = np.degrees(new_lon)
    # Adjust to +/- 180 degrees as required.
    new_lon = np.where(new_lon > 180.0, new_lon - 360.0, new_lon)

    return new_lat, new_lon


def global_curv(
    central: iris.cube.Cube | iris.cube.CubeList,
    radius: float,
    num_radial_points: int = 16,
    tol: float = 200.0,
) -> iris.cube.Cube | iris.cube.CubeList:
    """Calculate the CURV for a global model.

    Parameters
    ----------
    central: iris.cube.Cube | iris.cube.CubeList
        The mean sea level pressure or geopotential height field that acts as the central
        point for determining the curvature around.
    radius: float
        The radius of interest for CURV to be calculated over. It must be a positive
        value greater than zero.
    num_radial_points: integer, default 16.
        The number of points around your central point to consider. It defaults
        to 16, but you can also consider 8 points.
    tol: float, default 200.0
        The tolerance for the CURV calculation. This is used to help reduce noise
        in the field. The current default is 200.0. It takes the units of the field
        you are considering Pascals for pressure, metres for geopotenital height. It
        can be zero or a positive value.

    Returns
    -------
    curv: iris.cube.Cube | iris.cube.CubeList
        The results of the CURV calculation as either a Cube or a CubeList.

    Raises
    ------
    ValueError
        If the radius is not a positive value larger than zero.
        If the number of radial points specified is not 8 or 16.
        If the tolerance is less than zero.

    Notes
    -----
    The Curvature Using Radial Variance (CURV) is a measure of how anticyclonically or
    cyclonically curved a meteorological field is. It was proposed by [Robertsetal2026]_,
    where further details can be found.

    The CURV of a field is calculated by considering the difference between a central
    point and its surroundings. The surroundings consist of 8 or 16 points a specified
    distance from the central point. The scale of the distance will depend upon what
    phenomena the user is interested in. It is recommended, when considering synoptic scales,
    to use a value of 2000 km. In reality, a scale of 5(dx), for gridlength dx, is considered
    to be a sensible minimum distance. The points are located based on a nearest neighbour approach.
    The CURV is then calculated as the binary sum of whether the surrounding points have larger
    values (or smaller values) than the control point being assigned either negative or positive one,
    respectively. So for a cyclonic situation the surroundings will have a larger value than the
    central point and will all be assigned -1, the sum thus results in a value of -8 or -16 depending
    on how many radial points were considered. The reverse is true for an anticyclonic situation.
    Straight flows or cols will be represented with a score of zero.

    To reduce artefacts where small changes in pressure are negligible, but could impact the
    calculation, a tolerance can be introduced. In this instance if the surroundings - central point
    is larger than the positive of the tolerance, or smaller than the negative of the tolerance, a
    value binary value will be prescribed, otherwise a value of zero is assigned in the binary sum.
    If a tolerance is introduced the values of CURV will have increments of one between the maxima
    and minima; if a tolerance is not used (tol = 0) the values will have increments of two. A recommended
    tolerance is half the standard contour interval for that diagnostic (e.g. 2 hPa for pressure, and 3 dam
    for geopotenital height).

    The values of CURV are the same irrespective of hemisphere as it focuses purely on the magnitude
    of the field. It is calculated irrespective of wind shear or the direction of the flow.

    Furthermore, CURV is applicable across the whole globe. Values in the tropics can be used to
    infer curvature related to Tropical Cyclones or convection. Values in the extra-tropics and poles
    can be used to infer synoptic-scale circulation patterns.

    This diagnostic can also be applied for conditional evaluation and verification. For example,
    CURV can be used to identify model performance in anticyclonic situations compared to cyclonic
    situations.
    """
    if radius <= 0:
        raise ValueError(
            f"Radius should be a positive value larger than 0. You have provided {radius}."
        )

    if (num_radial_points == 8) or (num_radial_points == 16):
        # Calculate the bearings around the central point that you are interested in.
        bearing = np.linspace(0.0, 360.0, num_radial_points + 1)[:-1]
    else:
        raise ValueError(
            f"Number of radial points should be 8 or 16. You have provided {num_radial_points}."
        )

    if tol < 0:
        raise ValueError(
            f"Tolerance should be greater than or equal to 0. You have provided {tol}."
        )

    logger.info(
        f"CURV calculated base on {num_radial_points} radial points, a {radius} km radius and {tol} tolerance."
    )

    curv_cubes = iris.cube.CubeList([])
    for cube in iter_maybe(central):
        # Copy the central pressure cube to keep structure for the CURV cube.
        curv = cube.copy()
        surroundings = []
        lats, lons = np.meshgrid(
            cube.coord("latitude").points, cube.coord("longitude").points
        )
        # For each bearing find the locations on the globe and create an array of surrounding points.
        for b in bearing:
            target_data = cube.copy()
            new_lat, new_lon = _lat_lon_identifier(
                lats,
                lons,
                radius,
                b,
            )
            new_lat_points = new_lat[0, :]
            new_lon_points = new_lon[:, 0]
            surround = target_data.interpolate(
                [("latitude", new_lat_points), ("longitude", new_lon_points)],
                iris.analysis.Nearest(),
            )
            surroundings.append(surround.data)
        surroundings = np.array(surroundings)
        # Subtract the central point from the surroundings.
        curv_data = surroundings - cube.data
        curv_data_binary = np.zeros(curv_data.shape)
        # Identify the points that are cyclonic above a tolerance.
        curv_data_binary[curv_data > tol] = -1.0
        # Identify the points that are anticyclonic below the negative of the tolerance.
        curv_data_binary[curv_data < -tol] = 1.0
        # Sum the binary values over the different bearings to find CURV.
        curv_data_collapsed = np.sum(curv_data_binary, 0)
        curv.data = curv_data_collapsed
        # Adjust the cubes meta data accordingly.
        curv.rename(f"CURV_calculated_from_{num_radial_points}_radial_points")
        curv.units = "1"
        curv_cubes.append(curv)
    # Return the CURV values as a cube or cubelist.
    if len(curv_cubes) == 1:
        return curv_cubes[0]
    else:
        return curv_cubes
