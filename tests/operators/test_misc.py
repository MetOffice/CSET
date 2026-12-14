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

"""Test miscellaneous operators."""

import datetime

import iris
import iris.analysis.calculus
import iris.coords
import iris.cube
import iris.exceptions
import numpy as np
import pytest
from iris.cube import CubeList

from CSET.operators import aggregate, misc


def test_noop_operator():
    """Passes through input unchanged."""
    a = 7
    b = misc.noop(a)
    assert a == b


def test_remove_attribute_cube(cube):
    """Remove attribute from a Cube."""
    assert "STASH" in cube.attributes
    cube = misc.remove_attribute(cube, "STASH")[0]
    assert "STASH" not in cube.attributes


def test_remove_attribute_cubelist(cubes):
    """Remove attribute from a CubeList."""
    for cube in cubes:
        assert "STASH" in cube.attributes
    cubes = misc.remove_attribute(cubes, "STASH")
    for cube in cubes:
        assert "STASH" not in cube.attributes


def test_combine_single_cube_into_cubelist(cube):
    """Test case of single cube into cubelist."""
    cubelist = misc.combine_cubes_into_cubelist(cube)
    expected_cubelist = "[<iris 'Cube' of air_temperature / (K) (time: 3; grid_latitude: 17; grid_longitude: 13)>]"
    assert repr(cubelist) in expected_cubelist


def test_combine_single_cubelist_into_cubelist(cube):
    """Test case of single cubelist into cubelist."""
    cubelist = misc.combine_cubes_into_cubelist(iris.cube.CubeList([cube, cube]))
    expected_cubelist = "[<iris 'Cube' of air_temperature / (K) (time: 3; grid_latitude: 17; grid_longitude: 13)>,\n<iris 'Cube' of air_temperature / (K) (time: 3; grid_latitude: 17; grid_longitude: 13)>]"
    assert repr(cubelist) in expected_cubelist


def test_combine_single_noncompliant_into_cubelist():
    """Test case of single object which isn't cube or cubelist."""
    with pytest.raises(TypeError):
        misc.combine_cubes_into_cubelist("hello")


def test_combine_multiple_cube_into_cubelist(cube):
    """Test case of multiple cube into cubelist."""
    cubelist = misc.combine_cubes_into_cubelist(cube, a=cube)
    expected_cubelist = "[<iris 'Cube' of air_temperature / (K) (time: 3; grid_latitude: 17; grid_longitude: 13)>,\n<iris 'Cube' of air_temperature / (K) (time: 3; grid_latitude: 17; grid_longitude: 13)>]"
    assert repr(cubelist) in expected_cubelist


def test_combine_multiple_cube_and_noncompliant_into_cubelist(cube):
    """Test case of a valid cube with some non compliant data which isn't cube or cubelist."""
    with pytest.raises(TypeError):
        misc.combine_cubes_into_cubelist(cube, a="hello")


def test_combine_multiple_cube_mixed_into_cubelist(cube):
    """Test case of multiple cubes and cubelist into cubelist."""
    cubelist = misc.combine_cubes_into_cubelist(cube, a=cube)
    out_cubelist = misc.combine_cubes_into_cubelist(cube, a=cubelist, b=cube)
    expected_cubelist = "[<iris 'Cube' of air_temperature / (K) (time: 3; grid_latitude: 17; grid_longitude: 13)>,\n<iris 'Cube' of air_temperature / (K) (time: 3; grid_latitude: 17; grid_longitude: 13)>,\n<iris 'Cube' of air_temperature / (K) (time: 3; grid_latitude: 17; grid_longitude: 13)>,\n<iris 'Cube' of air_temperature / (K) (time: 3; grid_latitude: 17; grid_longitude: 13)>]"
    assert repr(out_cubelist) in expected_cubelist


def test_difference(cube: iris.cube.Cube):
    """Test taking the difference between two cubes."""
    # Data preparation.
    other_cube = cube.copy()
    del other_cube.attributes["cset_comparison_base"]
    cubes = iris.cube.CubeList([cube, other_cube])

    # Take difference.
    difference_cube = misc.difference(cubes)

    # As both cubes use the same data, check the difference is zero.
    assert isinstance(difference_cube, iris.cube.Cube)
    assert np.allclose(
        difference_cube.data, np.zeros_like(difference_cube.data), atol=1e-9
    )
    assert difference_cube.standard_name is None
    assert difference_cube.long_name == "temperature_at_screen_level_difference"
    assert difference_cube.var_name == "air_temperature_difference"


def test_difference_standard_name_fallback(cube: iris.cube.Cube):
    """Test falling back to the standard name if no long name."""
    # Data preparation.
    cube.long_name = None
    other_cube = cube.copy()
    del other_cube.attributes["cset_comparison_base"]
    cubes = iris.cube.CubeList([cube, other_cube])

    # Take difference.
    difference_cube = misc.difference(cubes)

    assert difference_cube.standard_name is None
    assert difference_cube.long_name == "air_temperature_difference"
    assert difference_cube.var_name == "air_temperature_difference"


def test_difference_no_var_name_fallback(cube: iris.cube.Cube):
    """Test falling back to standard name if no var name."""
    # Data preparation.
    cube.var_name = None
    other_cube = cube.copy()
    del other_cube.attributes["cset_comparison_base"]
    cubes = iris.cube.CubeList([cube, other_cube])

    # Take difference.
    difference_cube = misc.difference(cubes)

    assert difference_cube.standard_name is None
    assert difference_cube.long_name == "temperature_at_screen_level_difference"
    assert difference_cube.var_name == "air_temperature_difference"


def test_difference_no_time_coord(cube):
    """Difference of cubes with no time coordinate."""
    c1 = cube.extract(iris.Constraint(time=datetime.datetime(2022, 9, 21, 3, 0)))
    c1.remove_coord("time")
    c2 = c1.copy()
    del c2.attributes["cset_comparison_base"]
    cubes = iris.cube.CubeList([c1, c2])
    difference_cube = misc.difference(cubes)
    assert isinstance(difference_cube, iris.cube.Cube)
    assert np.allclose(
        difference_cube.data, np.zeros_like(difference_cube.data), atol=1e-9
    )


def test_difference_no_common_points(cube):
    """Test exception when there are no common time points between cubes."""
    other_cube = cube.copy()
    # Offset times by 6 hours.
    new_times = other_cube.coord("time").points.copy()
    new_times += 6
    other_cube.coord("time").points = new_times
    del other_cube.attributes["cset_comparison_base"]
    cubes = iris.cube.CubeList([cube, other_cube])
    with pytest.raises(ValueError, match="No common time points found!"):
        misc.difference(cubes)


def test_difference_incorrect_number_of_cubes(cube):
    """Test exception when incorrect number of cubes provided."""
    no_cubes = iris.cube.CubeList([])
    with pytest.raises(ValueError, match="cubes should contain exactly 2 cubes."):
        misc.difference(no_cubes)

    one_cube = iris.cube.CubeList([cube])
    with pytest.raises(ValueError, match="cubes should contain exactly 2 cubes."):
        misc.difference(one_cube)

    three_cubes = iris.cube.CubeList([cube, cube, cube])
    with pytest.raises(ValueError, match="cubes should contain exactly 2 cubes."):
        misc.difference(three_cubes)


def test_difference_different_data_shape_regrid(cube):
    """Test when data shape differs, but gets regridded.

    For any cube shapes differ.
    """
    rearranged_cube = cube.copy()
    rearranged_cube = rearranged_cube[:, :, 1:]
    del cube.attributes["cset_comparison_base"]
    cubes = iris.cube.CubeList([rearranged_cube, cube])
    difference = misc.difference(cubes)
    assert isinstance(difference, iris.cube.Cube)
    assert difference.shape == cube.shape
    assert difference.shape != rearranged_cube.shape


def test_difference_grid_staggering_regrid(cube):
    """Test when data considered on staggered grid, so gets regridded."""
    rearranged_cube = cube.copy()
    rearranged_cube.rename("eastward_wind_at_10m")
    del cube.attributes["cset_comparison_base"]
    cubes = iris.cube.CubeList([rearranged_cube, cube])
    difference = misc.difference(cubes)
    assert isinstance(difference, iris.cube.Cube)
    assert difference.shape == cube.shape


def test_difference_different_model_types(cube):
    """Other cube is flipped when model types differ."""
    flipped = cube.copy()
    flipped_coord = flipped.coord("grid_latitude")
    flipped_coord.points = np.flip(flipped_coord.points)
    flipped.data = np.flip(flipped.data, flipped_coord.cube_dims(flipped))
    del flipped.attributes["cset_comparison_base"]
    cubes = iris.cube.CubeList([cube, flipped])

    # Take difference.
    difference_cube = misc.difference(cubes)

    assert isinstance(difference_cube, iris.cube.Cube)
    # As both cubes use the same data, check the difference is zero.
    assert np.allclose(
        difference_cube.data, np.zeros_like(difference_cube.data), atol=1e-9
    )


def test_difference_flip_pressure_order(transect_source_cube):
    """Test that pressure coord is flipped if discreasing."""
    cb = transect_source_cube.copy()
    flipped = transect_source_cube.copy()
    flipped_coord = flipped.coord("pressure")
    flipped_coord.points = np.flip(flipped_coord.points)
    flipped.data = np.flip(flipped.data, flipped_coord.cube_dims(flipped))
    del flipped.attributes["cset_comparison_base"]
    cubes = iris.cube.CubeList([cb, flipped])

    # Take difference.
    difference_cube = misc.difference(cubes)

    # If flipped correctly, difference should be zero as same cubes.
    assert np.allclose(
        difference_cube.data, np.zeros_like(difference_cube.data), atol=1e-9
    )


def test_extract_common_time_points():
    """Common times are selected."""
    coord1 = iris.coords.DimCoord(
        [0, 24, 48], standard_name="time", units="hours since 1970-01-01"
    )
    coord2 = iris.coords.DimCoord(
        [0, 24, 48], standard_name="time", units="hours since 1970-01-02"
    )
    c1 = iris.cube.Cube(
        [1, 2, 3], long_name="my_var", dim_coords_and_dims=[(coord1, 0)]
    )
    c2 = iris.cube.Cube(
        [2, 3, 4], long_name="my_var", dim_coords_and_dims=[(coord2, 0)]
    )
    cube_list = CubeList([c1, c2])
    common_cubes = misc.extract_common_time_points(cube_list)
    assert all(common_cubes[0].coord("time").points == [24, 48])
    assert all(common_cubes[1].coord("time").points == [0, 24])


def test_extract_common_time_points_hour():
    """Common hours are selected."""
    coord1 = iris.coords.DimCoord([0, 6, 12], long_name="hour", units="hours")
    coord2 = iris.coords.DimCoord([6, 12, 18], long_name="hour", units="hours")
    c1 = iris.cube.Cube(
        [1, 2, 3], long_name="my_var", dim_coords_and_dims=[(coord1, 0)]
    )
    c2 = iris.cube.Cube(
        [2, 3, 4], long_name="my_var", dim_coords_and_dims=[(coord2, 0)]
    )
    cube_list = CubeList([c1, c2])
    common_cubes = misc.extract_common_time_points(cube_list)
    assert all(common_cubes[0].coord("hour").points == [6, 12])
    assert common_cubes[0] == common_cubes[1]


def test_extract_common_time_points_no_time_coord():
    """Cubes without time coordinates are passed through unchanged."""
    coord = iris.coords.DimCoord([1, 2, 3], long_name="number", units="1")
    c1 = iris.cube.Cube([1, 2, 3], long_name="my_var", dim_coords_and_dims=[(coord, 0)])
    c2 = c1.copy()
    cube_list = CubeList([c1, c2])
    common_cubes = misc.extract_common_time_points(cube_list)
    assert common_cubes[0] == c1
    assert common_cubes[1] == c2


def test_extract_common_time_points_no_overlap():
    """ValueError when there are no common times."""
    coord1 = iris.coords.DimCoord(
        [0, 6, 12], standard_name="time", units="hours since 1970-01-01"
    )
    coord2 = iris.coords.DimCoord(
        [18, 24, 30], standard_name="time", units="hours since 1970-01-01"
    )
    c1 = iris.cube.Cube(
        [1, 2, 3], long_name="my_var", dim_coords_and_dims=[(coord1, 0)]
    )
    c2 = iris.cube.Cube(
        [4, 5, 6], long_name="my_var", dim_coords_and_dims=[(coord2, 0)]
    )
    cube_list = CubeList([c1, c2])
    with pytest.raises(ValueError, match="No common time points found!"):
        misc.extract_common_time_points(cube_list)


def test_convert_units(cube):
    """Test conversion of units."""
    new_cube = misc.convert_units(cube, "Celsius")
    expected_cube = cube.copy()
    expected_cube -= 273.15
    expected_cube.units = "Celsius"
    expected_cube.rename(f"{expected_cube.name()}_{expected_cube.units}")
    assert expected_cube.units == new_cube.units
    assert np.allclose(expected_cube.data, new_cube.data, rtol=1e-6, atol=1e-2)


def test_convert_units_cubelist(cube):
    """Test converting units of a cubelist."""
    cube_list = iris.cube.CubeList([cube, cube])
    new_cubelist = misc.convert_units(cube_list, "Celsius")
    expected_cubelist = iris.cube.CubeList([])
    for original_cube in cube_list:
        cube_a = original_cube.copy()
        cube_a -= 273.15
        cube_a.units = "Celsius"
        expected_cubelist.append(cube_a)
    for actual, expected in zip(new_cubelist, expected_cubelist, strict=True):
        assert actual.units == expected.units
        assert np.allclose(actual.data, expected.data, rtol=1e-6, atol=1e-2)


def test_rename_cube(cube):
    """Test renaming of a cube."""
    new_cube = misc.rename_cube(cube, "air_temperature_at_screen_level")
    assert new_cube.name() == "air_temperature_at_screen_level"


def test_rename_cube_for_cubelist(cube):
    """Test renaming of cubes in a cubelist."""
    cube_list = iris.cube.CubeList([cube, cube])
    new_cubelist = misc.rename_cube(cube_list, "air_temperature_at_screen_level")
    for new in new_cubelist:
        assert new.name() == "air_temperature_at_screen_level"


def test_set_model_name(cube):
    """Only the named variable is relabelled; an absent variable is a no-op."""
    target = cube.copy()
    target.var_name = "sensor_a"
    other = cube.copy()
    other.var_name = "sensor_b"
    cubes = iris.cube.CubeList([target, other])
    result = misc.set_model_name(cubes, "sensor_a", "Sensor A")
    assert result[0].attributes["model_name"] == "Sensor A"
    assert "model_name" not in result[1].attributes
    result = misc.set_model_name(cubes, "not_there", "Name")
    assert len(result) == 2


def test_fill_gaps(cube):
    """Masked and NaN points are filled from the backup, which is then dropped."""
    primary = cube.copy(np.ma.masked_array(np.ones(cube.shape), mask=False))
    primary.var_name = "a"
    primary.data[0] = np.ma.masked
    primary.data[1] = np.nan
    backup = cube.copy(np.full(cube.shape, 5.0))
    backup.var_name = "a_B"
    result = misc.fill_gaps(iris.cube.CubeList([primary, backup]), "a", "a_B")
    assert [c.var_name for c in result] == ["a"]
    assert np.all(result[0].data[0] == 5.0)
    assert np.all(result[0].data[1] == 5.0)
    assert np.all(result[0].data[2] == 1.0)
    # A missing or identical backup leaves the cubes unchanged.
    assert len(misc.fill_gaps(iris.cube.CubeList([primary]), "a", "a_B")) == 1
    assert len(misc.fill_gaps(iris.cube.CubeList([primary]), "a", "a")) == 1


def test_soil_moisture_to_volume_fraction(cube):
    """Model kg m-2 becomes % using the layer thickness; other cubes pass through."""
    model = cube.copy(np.full(cube.shape, 80.0))
    model.units = "kg m-2"
    model.add_aux_coord(
        iris.coords.AuxCoord(
            0.225, bounds=[0.1, 0.35], standard_name="depth", units="m"
        )
    )
    obs = cube.copy()
    obs.units = "%"
    result = misc.soil_moisture_to_volume_fraction(iris.cube.CubeList([model, obs]))
    assert result[0].units == "%"
    np.testing.assert_allclose(result[0].data, 32.0)
    assert result[1].units == "%"
    np.testing.assert_array_equal(result[1].data, cube.data)


def test_remove_attribute_merging_cubes(ensemble_cube):
    """Test removing attributes from a cube and checking they merge."""
    cube_day1 = ensemble_cube[0, :, :]
    cube_day2 = ensemble_cube[1, :, :]
    cube_day2.attributes["history"] = "adding attribute to remove"
    cubelist = iris.cube.CubeList([cube_day1, cube_day2])
    cubelist = misc.remove_attribute(cubelist, attribute="history")
    # assert cubelist is of length 1 to show cubes have merged properly.
    assert len(cubelist) == 1


def test_slice_cube_on_common_levels(vertical_profile_cube):
    """Test that cube has points extracted."""
    assert np.allclose(
        vertical_profile_cube.coord("pressure").points,
        [700, 850, 950, 1000],
        rtol=1e-6,
        atol=1e-2,
    )
    output = misc._slice_cube_on_levels(vertical_profile_cube, "pressure", [700, 950])
    assert np.allclose(
        output.coord("pressure").points, [700, 950], rtol=1e-6, atol=1e-2
    )


def test_extract_common_points_cubelist(vertical_profile_cube):
    """Test handling of function not being handed a CubeList."""
    with pytest.raises(
        TypeError, match="Not a CubeList, got type <class 'iris.cube.Cube'>"
    ):
        misc.extract_common_points(cubes=vertical_profile_cube, coordinate="pressure")


def test_extract_common_points_nocoord(vertical_profile_cube):
    """Test handling of no coordinate exists."""
    with pytest.raises(
        ValueError, match="Both cubes must have an notacoord coordinate"
    ):
        misc.extract_common_points(
            cubes=iris.cube.CubeList([vertical_profile_cube, vertical_profile_cube]),
            coordinate="notacoord",
        )


def test_extract_common_points_ensure_working(vertical_profile_cube):
    """Test that correct common points returned."""
    cube1 = vertical_profile_cube.copy()
    cube2 = vertical_profile_cube.copy()
    cube1 = cube1[:, 0:3]
    assert np.allclose(
        cube1.coord("pressure").points, [700, 850, 950], rtol=1e-6, atol=1e-2
    )
    cube2 = cube2[:, 1:]
    assert np.allclose(
        cube2.coord("pressure").points, [850, 950, 1000], rtol=1e-6, atol=1e-2
    )
    output = misc.extract_common_points(
        cubes=iris.cube.CubeList([cube1, cube2]), coordinate="pressure"
    )
    assert np.allclose(
        output[0].coord("pressure").points, [850, 950], rtol=1e-6, atol=1e-2
    )
    assert np.allclose(
        output[1].coord("pressure").points, [850, 950], rtol=1e-6, atol=1e-2
    )


def test_extract_common_points_nocommonpoints(vertical_profile_cube):
    """Test handling if no common points."""
    cube1 = vertical_profile_cube.copy()
    cube2 = vertical_profile_cube.copy()
    cube1 = cube1[:, 0:2]
    assert np.allclose(cube1.coord("pressure").points, [700, 850], rtol=1e-6, atol=1e-2)
    cube2 = cube2[:, 2:]
    assert np.allclose(
        cube2.coord("pressure").points, [950, 1000], rtol=1e-6, atol=1e-2
    )
    with pytest.raises(ValueError, match="No common levels found"):
        misc.extract_common_points(
            cubes=iris.cube.CubeList([cube1, cube2]), coordinate="pressure"
        )


def test_remove_scalar_coord():
    """Test that scalar coordinate be removed."""
    # Create simple 1D cube
    data = np.arange(5)
    time = iris.coords.DimCoord(
        np.arange(5), standard_name="time", units="hours since 1970-01-01"
    )
    cube = iris.cube.Cube(data, dim_coords_and_dims=[(time, 0)])
    # Add a scalar coord
    realization = iris.coords.AuxCoord(1, long_name="realization")
    cube.add_aux_coord(realization)
    # Check it's present and scalar
    assert cube.coords("realization")
    assert cube.coord_dims("realization") == ()
    # Run function
    out = misc.remove_scalar_coords(cube, ["realization"])
    # Check it’s removed
    cube_out = out[0]
    assert not cube_out.coords("realization")


def test_not_remove_non_scalar_coord():
    """Test that non-scalar coordinate is not removed."""
    # Create 1D cube
    data = np.arange(5)
    time = iris.coords.DimCoord(
        np.arange(5), standard_name="time", units="hours since 1970-01-01"
    )
    cube = iris.cube.Cube(data, dim_coords_and_dims=[(time, 0)])
    # Confirm it's non-scalar
    assert cube.coord_dims("time") != ()
    # Run function
    out = misc.remove_scalar_coords(cube, ["time"])
    # Check it is still present
    cube_out = out[0]
    assert cube_out.coords("time")


def test_multiple_frt_common_time_coords(long_forecast_many_cubes):
    """Test different forecast periods."""
    period_1 = range(0, 50, 2)
    period_2 = range(0, 50, 3)
    period_3 = range(0, 50, 4)

    cube_list_1 = CubeList()
    cube_list_2 = CubeList()
    cube_list_3 = CubeList()
    for long_forecast_many_cube in long_forecast_many_cubes:
        cube_list_1.append(
            long_forecast_many_cube.extract(
                iris.Constraint(forecast_period=lambda fp: fp.point in period_1)
            )
        )
        cube_list_2.append(
            long_forecast_many_cube.extract(
                iris.Constraint(forecast_period=lambda fp: fp.point in period_2)
            )
        )
        cube_list_3.append(
            long_forecast_many_cube.extract(
                iris.Constraint(forecast_period=lambda fp: fp.point in period_3)
            )
        )

    cube_1 = aggregate.ensure_aggregatable_across_cases(cube_list_1)[0]
    cube_2 = aggregate.ensure_aggregatable_across_cases(cube_list_2)[0]
    cube_3 = aggregate.ensure_aggregatable_across_cases(cube_list_3)[0]

    cube_list_all = CubeList([cube_1, cube_2, cube_3])

    list_common_fp = misc.extract_common_time_points(cube_list_all)
    assert list_common_fp[0].coord("forecast_period") == list_common_fp[1].coord(
        "forecast_period"
    )
    assert list_common_fp[0].coord("forecast_period") == list_common_fp[2].coord(
        "forecast_period"
    )


def test_multiple_frt_common_time_coords_one_cube_no_frt(long_forecast_many_cubes):
    """Test different forecast periods failure due to one cube not having a frt."""
    period_1 = range(0, 50, 2)
    period_2 = range(0, 50, 2)
    period_3 = range(0, 50, 2)

    cube_list_1 = CubeList()
    cube_list_2 = CubeList()
    cube_list_3 = CubeList()
    for long_forecast_many_cube in long_forecast_many_cubes:
        cube_list_1.append(
            long_forecast_many_cube.extract(
                iris.Constraint(forecast_period=lambda fp: fp.point in period_1)
            )
        )
        cube_list_2.append(
            long_forecast_many_cube.extract(
                iris.Constraint(forecast_period=lambda fp: fp.point in period_2)
            )
        )
        cube_list_3.append(
            long_forecast_many_cube.extract(
                iris.Constraint(forecast_period=lambda fp: fp.point in period_3)
            )
        )

    cube_1 = aggregate.ensure_aggregatable_across_cases(cube_list_1)[0]
    cube_2 = aggregate.ensure_aggregatable_across_cases(cube_list_2)[0]
    cube_3 = aggregate.ensure_aggregatable_across_cases(cube_list_3)[0]

    cube_list_all = CubeList([cube_1, cube_2, cube_3])
    cube_list_all[1].remove_coord("forecast_reference_time")
    with pytest.raises(
        ValueError, match="All cubes must have a forecast_reference_time coordinate."
    ):
        misc.extract_common_time_points(cube_list_all)


def test_extract_common_time_points_single_cube(cube):
    """Test when single cube is given to extract_common_time_points."""
    cb = cube.copy()
    cb_list = CubeList([cb])

    assert cb == misc.extract_common_time_points(cb)
    assert cb_list == misc.extract_common_time_points(cb_list)


def test_ensure_same_frt(make_frt_cube):
    """Test _ensure_same_frt working."""
    cube1 = make_frt_cube([0, 24], [0, 6, 12])
    cube2 = make_frt_cube([0, 24], [0, 6, 12])
    cube3 = make_frt_cube([0, 24], [0, 6, 12])

    cube_list = CubeList([cube1, cube2, cube3])
    assert misc._ensure_same_frt(cube_list) is None


def test_ensure_same_frt_wrong_number_frt(make_frt_cube):
    """Test _ensure_same_frt with wrong number of frts in one cube."""
    cube1 = make_frt_cube([0, 24], [0, 6, 12])
    cube2 = make_frt_cube([0, 24], [0, 6, 12])
    cube3 = make_frt_cube([0, 24, 48], [0, 6, 12])

    cube_list = CubeList([cube1, cube2, cube3])
    with pytest.raises(
        ValueError, match="Cubes do not have same number of forecast_reference_times"
    ):
        misc._ensure_same_frt(cube_list)


def test_ensure_same_frt_wrong_frt(make_frt_cube):
    """Test _ensure_same_frt with wrong frt in one cube."""
    cube1 = make_frt_cube([0, 24], [0, 6, 12])
    cube2 = make_frt_cube([0, 24], [0, 6, 12])
    cube3 = make_frt_cube([0, 48], [0, 6, 12])

    cube_list = CubeList([cube1, cube2, cube3])
    with pytest.raises(
        ValueError, match="Cubes do not share the same forecast_reference_time values."
    ):
        misc._ensure_same_frt(cube_list)


def test_ensure_same_frt_one_cube_no_frt(make_frt_cube, make_simple_1d_time_cube):
    """Test _ensure_same_frt where one cube has no frt."""
    cube1 = make_frt_cube([0, 24], [0, 6, 12])
    cube2 = make_frt_cube([0, 24], [0, 6, 12])
    cube3 = make_simple_1d_time_cube(
        [0, 6, 12], "time", "hours since 2026-01-01 00:00:00"
    )

    cube_list = CubeList([cube1, cube2, cube3])
    with pytest.raises(
        ValueError, match="Cube does not contain any forecast_reference_times."
    ):
        misc._ensure_same_frt(cube_list)
