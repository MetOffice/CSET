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

import pytest

from CSET.operators import curvature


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
