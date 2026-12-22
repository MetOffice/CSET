# © Crown copyright, Met Office (2022-2024) and CSET contributors.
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

"""Tests regrid operator."""

import iris
import iris.coord_systems
import iris.cube
import numpy as np
import pytest

from CSET.operators import _utils, collapse, maths, read, regrid


# Session scope fixtures, so the test data only has to be loaded once.
@pytest.fixture(scope="session")
def regrid_source_cube() -> iris.cube.Cube:
    """Get a cube to regrid."""
    return read.read_cube(
        "tests/test_data/regrid/regrid_rectilinearGeogCS.nc", "surface_altitude"
    )


@pytest.fixture(scope="session")
def regrid_test_cube() -> iris.cube.Cube:
    """Get a regridded cube to compare."""
    return read.read_cube("tests/test_data/regrid/out_rectilinearGeogCS_0p5deg.nc")


def test_regrid_onto_cube(regrid_source_cube, regrid_test_cube):
    """Test regrid case where target cube to project onto is specified."""
    # Test 1: Rectilinear GeogCS grid case
    assert np.allclose(
        regrid.regrid_onto_cube(
            regrid_source_cube, regrid_test_cube, method="Linear"
        ).data,
        regrid_test_cube.data,
        rtol=1e-06,
        atol=1e-02,
    )


def test_regrid_onto_cube_cubes(regrid_source_cube, regrid_test_cube):
    """Test regrid case where target cube to project onto is specified for multiple cubes."""
    # Create cubelist with multiple cubes.
    cubelist_to_regrid = iris.cube.CubeList([regrid_source_cube, regrid_source_cube])
    # Regrid all those cubes.
    regridded_cubes = regrid.regrid_onto_cube(
        cubelist_to_regrid, regrid_test_cube, method="Linear"
    )
    # Check it regridded correctly.
    assert len(regridded_cubes) == 2
    for cube in regridded_cubes:
        lat_name, lon_name = _utils.get_cube_yxcoordname(cube)
        assert (
            cube.coord(lat_name).points == regrid_test_cube.coord(lat_name).points
        ).all()
        assert (
            cube.coord(lon_name).points == regrid_test_cube.coord(lon_name).points
        ).all()


def test_regrid_onto_xyspacing_cubes(regrid_source_cube):
    """Test regrid case where xyspacing to project onto is specified for multiple cubes."""
    # Create cubelist with multiple cubes
    cubelist_to_regrid = iris.cube.CubeList([regrid_source_cube, regrid_source_cube])
    regridded_cubes = regrid.regrid_onto_xyspacing(
        cubelist_to_regrid, xspacing=0.5, yspacing=0.5, method="Linear"
    )
    # Check it regridded correctly.
    # Input cube grid lats in range: -1 to 6.95; Input grid lons: 392. to 400.
    assert len(regridded_cubes) == 2
    for cube in regridded_cubes:
        lat_name, lon_name = _utils.get_cube_yxcoordname(cube)
        lat_coord = cube.coord(lat_name)
        lon_coord = cube.coord(lon_name)
        # Inclusive interval from -1.0 to 6.5 in steps of 0.5.
        assert (lat_coord.points == [x / 10.0 for x in range(-10, 70, 5)]).all()
        # Inclusive interval from 392.0 to 399.5 in steps of 0.5.
        assert (lon_coord.points == [x / 10.0 for x in range(3920, 3996, 5)]).all()


def test_regrid_onto_cube_unknown_crs(regrid_source_cube, regrid_test_cube):
    """Coordinate reference system is unrecognised."""
    lat_name, lon_name = _utils.get_cube_yxcoordname(regrid_source_cube)
    # Exchange X to unsupported coordinate system.
    source_changed_x = regrid_source_cube.copy()
    source_changed_x.coord(lon_name).coord_system = iris.coord_systems.OSGB()
    with pytest.raises(NotImplementedError):
        regrid.regrid_onto_cube(source_changed_x, regrid_test_cube, method="Linear")

    # Exchange Y to unsupported coordinate system.
    source_changed_y = regrid_source_cube.copy()
    source_changed_y.coord(lat_name).coord_system = iris.coord_systems.OSGB()
    with pytest.raises(NotImplementedError):
        regrid.regrid_onto_cube(source_changed_y, regrid_test_cube, method="Linear")


def test_regrid_onto_cube_non_callable_method(regrid_source_cube, regrid_test_cube):
    """Method exists but is not callable."""
    with pytest.raises(NotImplementedError):
        regrid.regrid_onto_cube(regrid_source_cube, regrid_test_cube, method="maths")


def test_regrid_onto_cube_unknown_method(regrid_source_cube, regrid_test_cube):
    """Method does not exist."""
    with pytest.raises(NotImplementedError):
        regrid.regrid_onto_cube(
            regrid_source_cube, regrid_test_cube, method="nonexistent"
        )


def test_regrid_onto_xyspacing(regrid_source_cube, regrid_test_cube):
    """Test regrid case where x and y spacing are specified."""
    # Test 1: Rectilinear GeogCS grid case
    assert np.allclose(
        regrid.regrid_onto_xyspacing(
            regrid_source_cube, xspacing=0.5, yspacing=0.5, method="Linear"
        ).data,
        regrid_test_cube.data,
        rtol=1e-06,
        atol=1e-02,
    )


def test_regrid_onto_xyspacing_unknown_crs(regrid_source_cube):
    """Coordinate reference system is unrecognised."""
    lat_name, lon_name = _utils.get_cube_yxcoordname(regrid_source_cube)
    # Exchange X to unsupported coordinate system.
    source_changed_x = regrid_source_cube.copy()
    source_changed_x.coord(lon_name).coord_system = iris.coord_systems.OSGB()
    with pytest.raises(NotImplementedError):
        regrid.regrid_onto_xyspacing(
            source_changed_x, xspacing=0.5, yspacing=0.5, method="Linear"
        )

    # Exchange Y to unsupported coordinate system.
    source_changed_y = regrid_source_cube.copy()
    source_changed_y.coord(lat_name).coord_system = iris.coord_systems.OSGB()
    with pytest.raises(NotImplementedError):
        regrid.regrid_onto_xyspacing(
            source_changed_y, xspacing=0.5, yspacing=0.5, method="Linear"
        )


def test_regrid_onto_xyspacing_non_callable_method(regrid_source_cube):
    """Method exists but is not callable."""
    with pytest.raises(NotImplementedError):
        regrid.regrid_onto_xyspacing(
            regrid_source_cube, xspacing=0.5, yspacing=0.5, method="maths"
        )


def test_regrid_onto_xyspacing_unknown_method(regrid_source_cube):
    """Method does not exist."""
    with pytest.raises(NotImplementedError):
        regrid.regrid_onto_xyspacing(
            regrid_source_cube, xspacing=0.5, yspacing=0.5, method="nonexistent"
        )


def test_regrid_to_single_point(cube):
    """Test extracting a single point.

    Input test cube is defined on rotated grid lon [354.94, 363.04], lat [-3.72, 7.04]
    Test that the grid latitude rotation works without grid_longitude callback.
    """
    regrid_cube = regrid.regrid_to_single_point(
        cube, 0.5, -1.5, "rotated", "Nearest", boundary_margin=1
    )
    lat_name, lon_name = _utils.get_cube_yxcoordname(regrid_cube)
    lat_coord = regrid_cube.coord(lat_name)
    lon_coord = regrid_cube.coord(lon_name)
    assert lat_coord.shape == (1,)
    assert lon_coord.shape == (1,)
    assert lat_coord.points[0] == 0.5
    assert lon_coord.points[0] == -1.5


def test_regrid_to_single_point_east(cube):
    """Test extracting a single point.

    Input test cube is defined on rotated grid lon [354.94, 363.04], lat [-3.72, 7.04]
    Test that the grid latitude rotation works when the
    centre of the grid is too far east (that is, the centre
    of the longitude range is further east than 180 deg).
    """
    cube_fix = read._grid_longitude_fix_callback(cube)
    regrid_cube = regrid.regrid_to_single_point(
        cube_fix, 0.5, -1.5, "rotated", "Nearest", boundary_margin=1
    )
    lat_name, lon_name = _utils.get_cube_yxcoordname(regrid_cube)
    lat_coord = regrid_cube.coord(lat_name)
    lon_coord = regrid_cube.coord(lon_name)
    assert lat_coord.shape == (1,)
    assert lon_coord.shape == (1,)
    assert lat_coord.points[0] == 0.5
    assert lon_coord.points[0] == -1.5


def test_regrid_to_single_point_west(cube):
    """Test extracting a single point.

    Test that the grid latitude rotation works when the
    centre of the grid is too far west (that is, the centre
    of the longitude range is further west than -180 deg).
    """
    long_coord = cube.coord("grid_longitude").points.copy()
    long_coord -= 720.0
    cube.coord("grid_longitude").points = long_coord
    cube_fix = read._grid_longitude_fix_callback(cube)
    regrid_cube = regrid.regrid_to_single_point(
        cube_fix, 0.5, -1.5, "rotated", "Nearest", boundary_margin=1
    )
    lat_name, lon_name = _utils.get_cube_yxcoordname(regrid_cube)
    lat_coord = regrid_cube.coord(lat_name)
    lon_coord = regrid_cube.coord(lon_name)
    assert lat_coord.shape == (1,)
    assert lon_coord.shape == (1,)
    assert lat_coord.points[0] == 0.5
    assert lon_coord.points[0] == -1.5


def test_regrid_to_single_point_longitude_transform_1(cube):
    """Test extracting a single point.

    Test that, if a longitude selection is made that is too
    far east (further east than 180 deg), the code corrects it
    back into the standard range (-180 deg to 180 deg).
    """
    regrid_cube = regrid.regrid_to_single_point(
        cube, 0.5, 358.5, "rotated", "Nearest", boundary_margin=1
    )
    lat_name, lon_name = _utils.get_cube_yxcoordname(regrid_cube)
    lat_coord = regrid_cube.coord(lat_name)
    lon_coord = regrid_cube.coord(lon_name)
    assert lat_coord.shape == (1,)
    assert lon_coord.shape == (1,)
    assert lat_coord.points[0] == 0.5
    assert lon_coord.points[0] == -1.5


def test_regrid_to_single_point_longitude_transform_2(cube):
    """Test extracting a single point.

    Test that, if a longitude selection is made that is too
    far west (further west than -180 deg), the code corrects it
    back into the standard range (-180 deg to 180 deg).
    """
    regrid_cube = regrid.regrid_to_single_point(
        cube, 0.5, -361.5, "rotated", "Nearest", boundary_margin=1
    )
    lat_name, lon_name = _utils.get_cube_yxcoordname(regrid_cube)
    lat_coord = regrid_cube.coord(lat_name)
    lon_coord = regrid_cube.coord(lon_name)
    assert lat_coord.shape == (1,)
    assert lon_coord.shape == (1,)
    assert lat_coord.points[0] == 0.5
    assert lon_coord.points[0] == -1.5


def test_regrid_to_single_point_realworld(cube):
    """Test extracting a single point.

    Test that, if a real world coordinate is specified, the code is
    mapping this point correctly onto the rotated grid.
    Note this test does not require longitude inputs within range +/- 180.
    """
    regrid_cube = regrid.regrid_to_single_point(
        cube, 52.98, -5.0, "realworld", "Nearest", boundary_margin=1
    )
    expected_array = "array(288.59375, dtype=float32)"
    assert repr(regrid_cube[0].data) == expected_array


def test_regrid_to_single_point_rotated(cube):
    """Test extracting a single point.

    Test that, if a rotated coordinate is specified, the answer
    matches the corresponding coordinate on the real world grid.
    Note this test does not require longitude inputs within range +/- 180.
    """
    regrid_cube = regrid.regrid_to_single_point(
        cube, 0.5, -1.5, "rotated", "Nearest", boundary_margin=1
    )
    expected_array = "array(288.59375, dtype=float32)"
    assert repr(regrid_cube[0].data) == expected_array


def test_regrid_to_single_point_missing_coord(cube):
    """Missing coordinate raises error."""
    # Missing X coordinate.
    source = cube.copy()
    source.remove_coord("grid_longitude")
    with pytest.raises(ValueError):
        regrid.regrid_to_single_point(
            source, 0.5, 358.5, "rotated", "Nearest", boundary_margin=1
        )

    # Missing Y coordinate.
    source = cube.copy()
    source.remove_coord("grid_latitude")
    with pytest.raises(ValueError):
        regrid.regrid_to_single_point(source, 0.5, 358.5, "rotated", "Nearest")


def test_longitude_fix_callback_missing_coord(cube):
    """Missing coordinate raises error."""
    # Missing X coordinate.
    source = cube.copy()
    source.remove_coord("grid_longitude")
    cube_fix = read._grid_longitude_fix_callback(source.copy())
    assert cube_fix == source

    # Missing Y coordinate.
    source = cube.copy()
    source.remove_coord("grid_latitude")
    cube_fix = read._grid_longitude_fix_callback(source.copy())
    assert cube_fix == source


def test_regrid_to_single_point_unknown_crs_x(cube):
    """X coordinate reference system is unrecognised."""
    # Exchange to unsupported coordinate system.
    cube.coord("grid_longitude").coord_system = iris.coord_systems.OSGB()
    with pytest.raises(NotImplementedError):
        regrid.regrid_to_single_point(cube, 0.5, 358.5, "rotated", "Nearest")


def test_regrid_to_single_point_unknown_crs_y(cube):
    """Y coordinate reference system is unrecognised."""
    # Exchange to unsupported coordinate system.
    cube.coord("grid_latitude").coord_system = iris.coord_systems.OSGB()
    with pytest.raises(NotImplementedError):
        regrid.regrid_to_single_point(cube, 0.5, 358.5, "rotated", "Nearest")


def test_regrid_to_single_point_outside_domain_longitude(regrid_source_cube):
    """Error if coordinates are outside the model domain."""
    with pytest.raises(ValueError):
        regrid.regrid_to_single_point(
            regrid_source_cube, 0.5, 178.5, "rotated", "Nearest"
        )


def test_regrid_to_single_point_outside_domain_latitude(regrid_source_cube):
    """Error if coordinates are outside the model domain."""
    with pytest.raises(ValueError):
        regrid.regrid_to_single_point(
            regrid_source_cube, 80.5, 358.5, "rotated", "Nearest"
        )


@pytest.mark.filterwarnings("ignore:Selected point is within")
def test_regrid_to_single_point_unknown_method(cube):
    """Method does not exist."""
    with pytest.raises(NotImplementedError):
        regrid.regrid_to_single_point(cube, 0.5, 358.5, "rotated", method="nonexistent")


@pytest.mark.filterwarnings(
    "ignore:this date/calendar/year zero convention is not supported by CF"
)
def test_boundary_warning(regrid_source_cube):
    """Ensures a warning is raised when chosen point is too close to boundary."""
    with pytest.warns(
        regrid.BoundaryWarning, match="Selected point is within 8 gridlengths"
    ) as warning:
        regrid.regrid_to_single_point(
            regrid_source_cube, -0.9, 393.0, "rotated", "Nearest"
        )

    assert len(warning) == 1
    assert issubclass(warning[-1].category, regrid.BoundaryWarning)


def test_regrid_to_single_point_realworld_cubelist(cube):
    """Test extracting a single point for a CubeList.

    Test that, if a real world coordinate is specified, the code is
    mapping this point correctly onto the rotated grid.
    Note this test does not require longitude inputs within range +/- 180.
    """
    # Create a cube list from cube.
    cubes = iris.cube.CubeList([cube, cube])
    regrid_cubes = regrid.regrid_to_single_point(
        cubes, 52.98, -5.0, "realworld", "Nearest", boundary_margin=1
    )
    expected_array = "array(288.59375, dtype=float32)"
    # Assert no data is lost.
    assert len(regrid_cubes) == 2
    # Assert each cube matches expected array.
    for regrid_cube in regrid_cubes:
        assert repr(regrid_cube[0].data) == expected_array


def test_regrid_to_single_point_failure_on_lat_distance(cardington_cube):
    """Test error raised when model lat point is too far from obs point."""
    with pytest.raises(
        ValueError,
        match="Selected point is too far from the specified coordinates. It should be within 0.1 degrees",
    ):
        regrid.regrid_to_single_point(cardington_cube, 52.1, -0.6, "realworld")


def test_regrid_to_single_point_failure_on_lon_distance(cardington_cube):
    """Test error raised when model lon point is too far from obs point."""
    with pytest.raises(
        ValueError,
        match="Selected point is too far from the specified coordinates. It should be within 0.1 degrees",
    ):
        regrid.regrid_to_single_point(cardington_cube, 54, -0.4, "realworld")


def test_regrid_to_single_point_returns_close_single_point_cube(cardington_cube):
    """Test same single point cube is returned when close to obs point."""
    test_cube = cardington_cube.copy()
    expected_cube = regrid.regrid_to_single_point(test_cube, 52.11, -0.45, "realworld")
    assert cardington_cube == expected_cube


def test_regrid_to_point_cube(cube):
    """Test regridding 2D Cube to 1D Cube of points."""
    point_cube = collapse.collapse(cube, ["grid_latitude"], "MEAN")
    point_cube.remove_coord("grid_latitude")
    point_cube.coord("grid_longitude").rename("station")
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            np.arange(len(point_cube.coord("station").points)).astype(str),
            var_name="Station_Name",
        ),
        1,
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            cube.coord("grid_latitude").points[0:13], var_name="grid_latitude"
        ),
        1,
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            cube.coord("grid_longitude").points[0:13], var_name="grid_longitude"
        ),
        1,
    )
    regrid_cube = regrid.interpolate_to_point_cube(cube, point_cube)
    # Assert regridded cube has shape of point_cube.
    assert isinstance(regrid_cube, iris.cube.Cube)
    assert regrid_cube.shape == point_cube.shape
    assert regrid_cube.data.all() == cube.data[0:13].all()


def test_regrid_to_point_cubelist(cube):
    """Test regridding CubeList of 2D Cubes to 1D Cube of points."""
    point_cube = collapse.collapse(cube, ["grid_latitude"], "MEAN")
    point_cube.remove_coord("grid_latitude")
    point_cube.coord("grid_longitude").rename("station")
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            np.arange(len(point_cube.coord("station").points)).astype(str),
            var_name="Station_Name",
        ),
        1,
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            cube.coord("grid_latitude").points[0:13], var_name="grid_latitude"
        ),
        1,
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            cube.coord("grid_longitude").points[0:13], var_name="grid_longitude"
        ),
        1,
    )
    regrid_cube = regrid.interpolate_to_point_cube([cube, cube], point_cube)
    # Assert regridded cube has shape of point_cube.
    assert isinstance(regrid_cube, iris.cube.CubeList)
    assert regrid_cube[0].shape == point_cube.shape
    assert regrid_cube[1].shape == point_cube.shape
    assert regrid_cube[0].data.all() == cube.data[0:13].all()
    assert regrid_cube[1].data.all() == cube.data[0:13].all()


def test_regrid_to_point_cube_latlon(cube):
    """Test regridding 2D Cube to 1D Cube of lat/lon pints."""
    point_cube = collapse.collapse(cube, ["grid_latitude"], "MEAN")
    point_cube.remove_coord("grid_latitude")
    point_cube.coord("grid_longitude").rename("station")
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            np.arange(len(point_cube.coord("station").points)).astype(str),
            var_name="Station_Name",
        ),
        1,
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            cube.coord("grid_latitude").points[0:13], var_name="latitude"
        ),
        1,
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            cube.coord("grid_longitude").points[0:13], var_name="longitude"
        ),
        1,
    )
    regrid_cube = regrid.interpolate_to_point_cube(cube, point_cube)
    # Assert regridded cube has shape of point_cube.
    assert isinstance(regrid_cube, iris.cube.Cube)
    assert regrid_cube.shape == point_cube.shape
    # Assert masked output as grid_lat, grid_lon data cube not overlapping with lat, lon point_cube
    assert regrid_cube.data.mask.all()


def test_regrid_to_point_cube_latlot_with_frt(make_multi_frt_cube):
    """Test regridding 2D Cube to 1D Cube of lat/lon points with frt + forecast_period."""
    cube = make_multi_frt_cube(shape=(20, 20))
    point_cube = collapse.collapse(cube, ["grid_latitude"], "MEAN")
    point_cube.remove_coord("grid_latitude")
    point_cube.coord("grid_longitude").rename("station")
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            np.arange(len(point_cube.coord("station").points)).astype(str),
            var_name="Station_Name",
        ),
        2,
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            cube.coord("grid_latitude").points[0:20], var_name="latitude"
        ),
        2,
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            cube.coord("grid_longitude").points[0:20], var_name="longitude"
        ),
        2,
    )
    regrid_cube = regrid.interpolate_to_point_cube(cube, point_cube)
    # Assert regridded cube has shape of point_cube.
    assert isinstance(regrid_cube, iris.cube.Cube)
    assert regrid_cube.shape == point_cube.shape
    # Assert masked output as grid_lat, grid_lon data cube not overlapping with lat, lon point_cube
    assert regrid_cube.data.mask.all()


def test_vertical_interpolation(model_level_cube):
    """Test cube is vertically interpolated to a different level set."""
    # Create a target cube.
    target_cube = maths.differentiate(model_level_cube, "model_level_number")
    # Calculate the interpolation outside of the operator.
    expected_cube = model_level_cube.copy()
    expected_cube = expected_cube.interpolate(
        [("model_level_number", target_cube.coord("model_level_number").points)],
        iris.analysis.Linear(),
    )
    # Check that the operator is transformed onto the same vertical level set and the data matches.
    assert (
        regrid.vertical_interpolation(
            model_level_cube, coordinate="model_level_number", target=target_cube
        )
        .coord("model_level_number")
        .points
        == expected_cube.coord("model_level_number").points
    ).all()
    assert np.allclose(
        regrid.vertical_interpolation(
            model_level_cube, coordinate="model_level_number", target=target_cube
        ).data,
        expected_cube.data,
        rtol=1e-06,
        atol=1e-02,
    )


def test_vertical_interpolation_cubelist(model_level_cube):
    """Test CubeList is vertically interpolated to a different level set."""
    # Create a CubeList by using repeat data.
    input_list = iris.cube.CubeList([model_level_cube, model_level_cube])
    # Create the target CubeList.
    target_list = maths.differentiate(input_list, "model_level_number")
    # Use the operator to create an actual CubeList to check.
    actual_cubelist = regrid.vertical_interpolation(
        input_list, coordinate="model_level_number", target=target_list
    )
    # Create and expected results CubeList outside of the function.
    expected_cube = model_level_cube.copy()
    expected_cube = expected_cube.interpolate(
        [("model_level_number", target_list[0].coord("model_level_number").points)],
        iris.analysis.Linear(),
    )
    expected_cubelist = iris.cube.CubeList([expected_cube, expected_cube])
    # Check that the cubes in the CubeList have the same vertical interpolation applied correctly.
    for cube_a, cube_b in zip(actual_cubelist, expected_cubelist, strict=True):
        assert (
            cube_a.coord("model_level_number").points
            == cube_b.coord("model_level_number").points
        ).all()
        assert np.allclose(cube_a.data, cube_b.data, rtol=1e-06, atol=1e-02)


@pytest.fixture
def neighbourhood_test_cubes():
    """Create a small rotated-grid field and two station locations."""
    pole_latitude = 37.5
    pole_longitude = 177.5
    grid_system = iris.coord_systems.RotatedGeogCS(
        grid_north_pole_latitude=pole_latitude,
        grid_north_pole_longitude=pole_longitude,
    )
    grid_points = np.arange(-2, 3, dtype=float)
    forecast_reference_time = iris.coords.DimCoord(
        [0, 24],
        standard_name="forecast_reference_time",
        units="hours since 2020-01-01",
    )
    forecast_period = iris.coords.DimCoord(
        [6, 12],
        standard_name="forecast_period",
        units="hours",
    )
    model = iris.cube.Cube(
        np.broadcast_to(np.arange(25).reshape(1, 1, 5, 5), (2, 2, 5, 5)).copy(),
        long_name="air_temperature",
        units="K",
        dim_coords_and_dims=[
            (forecast_reference_time, 0),
            (forecast_period, 1),
            (
                iris.coords.DimCoord(
                    grid_points,
                    standard_name="grid_latitude",
                    units="degrees",
                    coord_system=grid_system,
                ),
                2,
            ),
            (
                iris.coords.DimCoord(
                    grid_points,
                    standard_name="grid_longitude",
                    units="degrees",
                    coord_system=grid_system,
                ),
                3,
            ),
        ],
    )

    station_lons, station_lats = iris.analysis.cartography.unrotate_pole(
        np.array([0.0, -2.0]),
        np.array([0.0, -2.0]),
        pole_lon=pole_longitude,
        pole_lat=pole_latitude,
    )
    point_cube = iris.cube.Cube(
        np.zeros(2),
        long_name="observations",
        dim_coords_and_dims=[(iris.coords.DimCoord([0, 1], long_name="station"), 0)],
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            np.array(["centre", "edge"]),
            long_name="Station_Name",
        ),
        (0,),
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            station_lats,
            standard_name="latitude",
            units="degrees",
        ),
        (0,),
    )
    point_cube.add_aux_coord(
        iris.coords.AuxCoord(
            station_lons,
            standard_name="longitude",
            units="degrees",
        ),
        (0,),
    )
    return model, point_cube


def test_interpolate_neighbourhood_to_point_cube(neighbourhood_test_cubes):
    """Extract full windows around rotated-grid station locations."""
    model, point_cube = neighbourhood_test_cubes

    output = regrid.interpolate_neighbourhood_to_point_cube(
        model,
        point_cube,
        npoints=3,
    )

    grid_data = np.arange(25).reshape(5, 5)
    assert output.shape == (2, 2, 2, 3, 3)
    assert np.array_equal(output.data[0, 0, 0], grid_data[1:4, 1:4])
    assert np.array_equal(output.data[0, 0, 1], grid_data[:3, :3])
    assert output.coord("Station_Name").points.tolist() == ["centre", "edge"]
    assert output.coord("latitude").points.shape == (2,)

    outputs = regrid.interpolate_neighbourhood_to_point_cube(
        iris.cube.CubeList([model, model.copy()]),
        point_cube,
        npoints=3,
    )
    assert isinstance(outputs, iris.cube.CubeList)
    assert len(outputs) == 2
    assert np.array_equal(outputs[1].data, output.data)


def test_interpolate_neighbourhood_to_point_cube_requires_odd_width(
    neighbourhood_test_cubes,
):
    """Reject even-sized neighbourhoods."""
    model, point_cube = neighbourhood_test_cubes

    with pytest.raises(ValueError, match="npoints must be odd"):
        regrid.interpolate_neighbourhood_to_point_cube(
            model,
            point_cube,
            npoints=2,
        )
