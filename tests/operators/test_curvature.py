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

"""Test curvature operators."""

import cf_units
import iris
import numpy as np
import pytest

from CSET.operators import curvature
from CSET.operators._atmospheric_constants import Ra


def test_global_curv_negative_radius(cube):
    """Test error raised when radius is negative."""
    with pytest.raises(
        ValueError,
        match="Radius should be a positive value larger than 0. You have provided -100.",
    ):
        curvature.global_curv(cube, radius=-100, num_radial_points=8, tol=0)


def test_global_curv_zero_radius(cube):
    """Test error raised when radius is zero."""
    with pytest.raises(
        ValueError,
        match="Radius should be a positive value larger than 0. You have provided 0.",
    ):
        curvature.global_curv(cube, radius=0, num_radial_points=8, tol=0)


def test_global_curv_num_radial_points_not_eight_or_sixteen(cube):
    """Test error raised when num_radial_points is not 8 or 16."""
    with pytest.raises(
        ValueError,
        match="Number of radial points should be 8 or 16. You have provided 12.",
    ):
        curvature.global_curv(cube, radius=1000, num_radial_points=12, tol=0)


def test_global_curv_negative_tolerance(cube):
    """Test error raised when tolerance is negative."""
    with pytest.raises(
        ValueError,
        match="Tolerance should be greater than or equal to 0. You have provided -200.",
    ):
        curvature.global_curv(cube, radius=1000, num_radial_points=8, tol=-200)


def test_global_curv_defaults(ERA5_pressure, CURV_default):
    """Test calculation of global curv against KGOs."""
    test_data = curvature.global_curv(ERA5_pressure, radius=2000)
    assert np.allclose(test_data.data, CURV_default.data, rtol=1e-6, atol=1e-2)
    assert test_data.name() == "CURV_calculated_from_16_radial_points"
    assert cf_units.Unit("1") == test_data.units


def test_global_curv_8points(ERA5_pressure, CURV_eight_points):
    """Test calculation of global curv with 8 points against KGOs."""
    test_data = curvature.global_curv(ERA5_pressure, radius=2000, num_radial_points=8)
    assert np.allclose(test_data.data, CURV_eight_points.data, rtol=1e-6, atol=1e-2)
    assert test_data.name() == "CURV_calculated_from_8_radial_points"


def test_global_curv_400tol(ERA5_pressure, CURV_tol):
    """Test calculation of global curv with tolerance of 400 hPa against KGOs."""
    test_data = curvature.global_curv(
        ERA5_pressure, radius=1000, num_radial_points=16, tol=400
    )
    assert np.allclose(test_data.data, CURV_tol.data, rtol=1e-6, atol=1e-2)


def test_global_curv_cubelist(ERA5_pressure, CURV_default):
    """Test global curv for calculation with a cubelist."""
    input_list = iris.cube.CubeList([ERA5_pressure, ERA5_pressure])
    expected_list = iris.cube.CubeList([CURV_default, CURV_default])
    actual_list = curvature.global_curv(input_list, radius=2000)

    for cube_a, cube_b in zip(expected_list, actual_list, strict=True):
        assert np.allclose(cube_a.data, cube_b.data, rtol=1e-6, atol=1e-2)


def test_lat_lon_finder():
    """Test latitude longitude calculation."""
    test_lat = 10
    test_lon = 0
    distance = 100
    bearing = [0, 45, 90, 270]
    test_lat_radians = np.radians(test_lat)
    test_lon_radians = np.radians(test_lon)
    test_bearing = np.radians(bearing)
    expected_lat = np.arcsin(
        np.sin(test_lat_radians) * np.cos(distance / Ra)
        + np.cos(test_lat_radians) * np.sin(distance / Ra) * np.cos(test_bearing)
    )
    expected_lon = test_lon_radians + np.arctan2(
        np.sin(test_bearing) * np.sin(distance / Ra) * np.cos(test_lat_radians),
        np.cos(distance / Ra) - np.sin(test_lat_radians) * np.sin(expected_lat),
    )

    expected_lat = np.degrees(expected_lat)
    expected_lon = np.degrees(expected_lon)
    expected_lon = np.where(expected_lon > 180.0, expected_lon - 360.0, expected_lon)
    actual_lat, actual_lon = curvature._lat_lon_identifier(
        test_lat, test_lon, distance, bearing
    )
    assert np.allclose(expected_lat, actual_lat, rtol=1e-6, atol=1e-2)
    assert np.allclose(expected_lon, actual_lon, rtol=1e-6, atol=1e-2)
