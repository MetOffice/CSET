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

"""Operators to calculate various forms or properties of wind."""

from __future__ import annotations

import logging

import iris
import numpy as np
from scipy.ndimage import gaussian_filter

from CSET._common import iter_maybe
from CSET.operators._utils import get_cube_yxcoordname
from CSET.operators.filters import apply_mask, generate_mask
from CSET.operators.maths import differentiate, normalize
from CSET.operators.regrid import regrid_onto_cube

logger = logging.getLogger(__name__)


def calculate_vector_wind(
    u: iris.cube.Cube | iris.cube.CubeList,
    v: iris.cube.Cube | iris.cube.CubeList,
) -> iris.cube.CubeList:
    """

    Calculate wind speed and wind-from direction from U and V components.

    Parameters
    ----------
    u : iris.cube.Cube or iris.cube.CubeList
        Zonal (eastward) wind component(s). If a CubeList is provided,
        it must contain one cube per model.

    v : iris.cube.Cube or iris.cube.CubeList
        Meridional (northward) wind component(s). Must correspond
        one-to-one with `u`.

    Returns
    -------
    iris.cube.CubeList
        CubeList containing, for each (u, v) pair:
        - wind_speed cube
        - wind_direction cube

    Notes
    -----
    - Pairs U and V cubes using zip(..., strict=True).
    - Regrids U onto V grid if coordinate shapes differ.
    - Speed = np.hypot(u, v).
    - Direction is meteorological "from" direction:
        (atan2(-u, -v) + 360) % 360.
    """
    out = iris.cube.CubeList()

    for u_cube, v_cube in zip(iter_maybe(u), iter_maybe(v), strict=True):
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

        u_lat, u_lon = get_cube_yxcoordname(u_cube)
        v_lat, v_lon = get_cube_yxcoordname(v_cube)

        if (
            u_cube.coord(u_lat).shape != v_cube.coord(v_lat).shape
            or u_cube.coord(u_lon).shape != v_cube.coord(v_lon).shape
        ):
            logger.debug(
                "Regridding U cube onto V cube grid for vector wind calculation."
            )
            u_cube = regrid_onto_cube(u_cube, v_cube, method="Linear")

        #  Check units.
        if u_cube.units != v_cube.units:
            raise ValueError("U and V cubes must have the same units.")

        # Compute vector wind.
        u_data = u_cube.data
        v_data = v_cube.data

        speed = np.hypot(u_data, v_data)
        direction = (np.degrees(np.arctan2(-u_data, -v_data)) + 360) % 360

        speed_cube = u_cube.copy(data=speed)
        speed_cube.rename("wind_speed")
        speed_cube.units = u_cube.units
        speed_cube.var_name = "wind_speed"

        direction_cube = u_cube.copy(data=direction)
        direction_cube.standard_name = "wind_from_direction"
        direction_cube.units = "degrees"
        direction_cube.long_name = "wind direction"
        direction_cube.var_name = "wind_from_direction"

        out.extend([speed_cube, direction_cube])

    return out


def convert_to_beaufort_scale(
    cubes: iris.cube.Cube | iris.cube.CubeList,
) -> iris.cube.Cube | iris.cube.CubeList:
    r"""Convert windspeed from m/s to the Beaufort Scale.

    Arguments
    ---------
    cubes: iris.cube.Cube | iris.cube.CubeList
        Cubes of windspeed to be converted.
        Required: `wind_speed_at_10m`.

    Returns
    -------
    iris.cube.Cube | iris.cube.CubeList
        Converted windspeed.

    Notes
    -----
    The relationship used to convert the windspeed from m/s to the Beaufort
    Scale is an empirical relationship (e.g., [Beer96]_):

    .. math:: F = \left(\frac{v}{0.836}\right)^{2/3}

    for F the Beaufort Force, and v the windspeed at 10 m in m/s.

    The Beaufort Scale was devised in 1805 by Rear Admiral Sir Francis Beaufort.
    It is a widely used windscale that categorises the winds into forces and provides
    human-understable names (e.g. gale). The table below shows the Beaufort Scale based
    on the Handbook of Meteorology ([Berryetal45]_).

    .. list-table:: Beaufort Scale
       :widths: 5 20 10 10 10
       :header-rows: 1

       * - Force [1]
         - Descriptor
         - Windspeed [m/s]
         - Windspeed [kn]
         - Windspeed [mph]
       * - 0
         - Calm
         - < 0.4
         - < 1
         - < 1
       * - 1
         - Light Air
         - 0.4 - 1.5
         - 1 - 3
         - 1 - 3
       * - 2
         - Light Breeze
         - 1.6 - 3.3
         - 4 - 6
         - 4 - 7
       * - 3
         - Gentle Breeze
         - 3.4 - 5.4
         - 7 - 10
         - 8 - 12
       * - 4
         - Moderate Breeze
         - 5.5 - 7.9
         - 11 - 16
         - 13 - 18
       * - 5
         - Fresh Breeze
         - 8.0 - 10.7
         - 17 - 21
         - 19 - 24
       * - 6
         - Strong Breeze
         - 10.8 - 13.8
         - 22 - 27
         - 25 - 31
       * - 7
         - Near Gale
         - 13.9 - 17.1
         - 28 - 33
         - 32 - 38
       * - 8
         - Gale
         - 17.2 - 20.7
         - 34 - 40
         - 39 - 46
       * - 9
         - Strong Gale
         - 20.8 - 24.4
         - 41 - 47
         - 47 - 54
       * - 10
         - Storm
         - 24.5 - 28.4
         - 48 - 55
         - 55 - 63
       * - 11
         - Violent Storm
         - 28.5 - 33.5
         - 56 - 63
         - 64 - 73
       * - 12 (+)
         - Hurricane
         - > 33.6
         - > 64
         - > 74

    The modern names have been used in this table. However, it should be noted
    for historical accuracy that Force 7 was originally "Moderate Gale", Force 8
    was originally "Fresh Gale", Force 10 was originally "Whole Gale", and
    Force 11 was originally "Storm". Force 9 can also be referred to as
    "Severe Gale". Furthermore, it should be noted that there is an extended
    Beaufort Scale, sometimes used for tropical cyclones. Hence, why values
    can reach above 12 in this diagnostic. However, these are not referred to
    in the table as anything above F12 is labelled as Hurricane force.

    Examples
    --------
    >>> Beaufort_Scale=wind.convert_to_Beaufort_scale(winds)
    """
    # Create and empty cubelist.
    winds = iris.cube.CubeList([])
    # Loop over cubelist.
    for cube in iter_maybe(cubes):
        # Copy cube so we do not overwrite data.
        wind_cube = cube.copy()
        # Divide data by 0.836.
        wind_cube /= 0.836
        # Raise to power of 2/3 to produce decimal Beaufort Scale.
        wind_cube.data **= 2.0 / 3.0
        # Round using even round (i.e. to nearest even number).
        wind_cube.data = np.round(wind_cube.data)
        # Convert units.
        wind_cube.units = "1"
        # Rename cube.
        wind_cube.rename(f"{cube.name()}_on_Beaufort_Scale")
        winds.append(wind_cube)
    # Output as single cube or cubelist depending on if cube of cubelist given
    # as input.
    if len(winds) == 1:
        return winds[0]
    else:
        return winds


def scz2(wind_gust, pressure):
    """Diagnose the Shallow Convective Zone (SCZ)."""
    # Differentiate with respect to time.
    # dugdt = differentiate(wind_gust, "time")
    dpdt = differentiate(pressure, "time")
    dpdt_mask = generate_mask(dpdt, "lt", 0.0)
    # Mask by points that are deepening only. The SCZ is expected to occur in developing cyclones.
    dugdlat = differentiate(wind_gust, "grid_latitude")
    dugdlat = regrid_onto_cube(dugdlat, dpdt_mask, method="Linear")
    dugdlat = normalize(dugdlat)
    ug_mask = apply_mask(dugdlat, dpdt_mask)
    scz = differentiate(ug_mask, "time")
    scz.data[scz.data <= 0] = np.nan
    scz.data[np.isnan(scz.data)] = 0
    scz = normalize(scz)
    scz.rename("SCZ")
    return scz


def scz(wind_gust, pressure, temperature):
    """Diagnose the SCZ."""
    scz_list = iris.cube.CubeList([])
    for ug, p, t in zip(
        iter_maybe(wind_gust),
        iter_maybe(pressure),
        iter_maybe(temperature),
        strict=True,
    ):
        coords = [coord.name() for coord in t.coords()]

        axes = (
            coords.index(get_cube_yxcoordname(t)[0]),
            coords.index(get_cube_yxcoordname(t)[1]),
        )

        Uxx = gaussian_filter(t.data, 3, axes=axes, order=(0, 2)) * 9
        Uyy = gaussian_filter(t.data, 3, axes=axes, order=(2, 0)) * 9
        Uxy = gaussian_filter(t.data, 3, axes=axes, order=(1, 1)) * 9

        trace = Uxx + Uyy
        det = np.sqrt((Uxx - Uyy) ** 2 + 4 * Uxy**2)

        l1 = (trace + det) / 2
        l2 = (trace - det) / 2

        ridge_strength = -l2
        ridge_strength[ridge_strength < 0.0] = 0.0

        ratio = np.abs(l1) / np.abs(l2) + 1e-10

        ridge_strength *= np.exp(-(ratio**2) / (2 * 0.5**2))

        scz_t = t.copy(data=ridge_strength)
        scz_t = normalize(scz_t)
        dpdt = differentiate(p, "time")
        dpdt_mask = generate_mask(dpdt, "lt", 0.0)

        scz_t = regrid_onto_cube(scz_t, dpdt_mask, method="Linear")
        scz_t = differentiate(scz_t, "time")
        scz_t.data[np.isnan(scz_t.data)] = 0
        scz_t = normalize(scz_t)
        scz_t.data[scz_t.data <= 0.0] = np.nan

        coords = [coord.name() for coord in t.coords()]

        axes = (
            coords.index(get_cube_yxcoordname(t)[0]),
            coords.index(get_cube_yxcoordname(t)[1]),
        )

        Uxx = gaussian_filter(ug.data, 3, axes=axes, order=(0, 2)) * 9
        Uyy = gaussian_filter(ug.data, 3, axes=axes, order=(2, 0)) * 9
        Uxy = gaussian_filter(ug.data, 3, axes=axes, order=(1, 1)) * 9

        trace = Uxx + Uyy
        det = np.sqrt((Uxx - Uyy) ** 2 + 4 * Uxy**2)

        l1 = (trace + det) / 2
        l2 = (trace - det) / 2

        ridge_strength = -l2
        ridge_strength[ridge_strength < 0.0] = 0.0

        ratio = np.abs(l1) / np.abs(l2) + 1e-10

        ridge_strength *= np.exp(-(ratio**2) / (2 * 0.5**2))

        scz_u = ug.copy(data=ridge_strength)
        scz_u = normalize(scz_u)
        scz_u = regrid_onto_cube(scz_u, dpdt_mask, method="Linear")
        scz_u = apply_mask(scz_u, dpdt_mask)
        scz_u = differentiate(scz_u, "time")
        scz_u.data[np.isnan(scz_u.data)] = 0
        scz_u = normalize(scz_u)
        scz_u.data[scz_u.data <= 0.0] = np.nan
        # tdiff = differentiate(t, "grid_longitude")
        # scz = tdiff
        scz = scz_u * scz_t
        scz.rename("SCZ")
        scz_list.append(scz)
    if len(scz_list) == 1:
        return scz_list[0]
    else:
        return scz_list
