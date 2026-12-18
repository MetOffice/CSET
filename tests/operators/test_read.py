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

"""Reading operator tests."""

import datetime
import logging
import os

import cf_units
import iris
import iris.coord_systems
import iris.coords
import iris.cube
import numpy as np
import pytest
from iris.time import PartialDateTime

from CSET.operators import collapse, constraints, read


def test_read_cubes():
    """Read cube and verify."""
    cubes = read.read_cubes("tests/test_data/air_temp.nc")
    assert len(cubes) == 3
    expected_cubes = [
        "<iris 'Cube' of air_temperature / (K) (time: 2; grid_latitude: 17; grid_longitude: 13)>",
        "<iris 'Cube' of air_temperature / (K) (time: 3; grid_latitude: 17; grid_longitude: 13)>",
    ]
    for cube in cubes:
        assert repr(cube) in expected_cubes


def test_read_cubes_generate_time_constraint():
    """Read cube, constrain the time coordinate and verify the correct time range."""
    cubes = read.read_cubes("tests/test_data/precipitation_360_day_calendar.nc")
    cube = cubes[0]

    print(cube.coord("time"))

    constraint = constraints.generate_time_constraint(
        time_start="2000-01-01T12:30", time_end="2000-01-01T14:00+01"
    )

    cube_constrained = cube.extract(constraint)

    time_coords = cube_constrained.coord("time")
    time_points = time_coords.units.num2date(time_coords.points)

    assert min(time_points) == PartialDateTime(2000, 1, 1, 12, 30, 0)
    # 14:30 is the max time below 15:00 within the file used for this test
    assert max(time_points) == PartialDateTime(2000, 1, 1, 14, 30, 0)

    print(time_coords)


def test_read_cubes_no_cubes_exception():
    """Exception raised when constraint gives no cubes."""
    with pytest.raises(read.NoDataError):
        read.read_cubes("tests/test_data/air_temp.nc", "non-existent")


def test_read_cubes_ensemble_with_realization_coord():
    """Read ensemble data from a single file with a realization dimension."""
    cubes = read.read_cubes("tests/test_data/exeter_ensemble_single_file.nc")
    # Check ensemble members have been merged into a single cube.
    assert len(cubes) == 1
    cube = cubes[0]
    # Check realization is an integer.
    for point in cube.coord("realization").points:
        assert isinstance(int(point), int)


def test_read_cubes_ensemble_separate_files():
    """Read ensemble from multiple files with the realization coord in file."""
    from CSET.operators import constraints

    cubes = read.read_cubes(
        "tests/test_data/exeter_em0?.nc",
        constraint=constraints.generate_stash_constraint("m01s03i236"),
    )
    # Check ensemble members have been merged into a single cube.
    assert len(cubes) == 1
    # Check realization is an integer.
    for point in cubes[0].coord("realization").points:
        assert isinstance(int(point), int)


def test_read_cubes_ensemble_without_realization_coord():
    """Read ensemble from multiple files without realization coord in file."""
    cubes = read.read_cubes("tests/test_data/ensemble_emX?.nc")
    # Check ensemble members have been merged into a single cube.
    assert len(cubes) == 1
    # Check each cube has separate realization coord point.
    assert cubes[0].coord("realization").points[0] == 1
    assert cubes[0].coord("realization").points[1] == 2


def test_read_cubes_merge_cubes_check_nonensemble():
    """Ensure merge_cubes_check_ensemble has no impact on non-ensemble input."""
    cubes = read.read_cubes("tests/test_data/air_temp.nc")
    merged_cubes = read._merge_cubes_check_ensemble(cubes)
    assert cubes == merged_cubes


def test_read_cubes_merge_cubes_check_ensemble():
    """Ensure merge_cubes_check_ensemble can generate merged cube from CubeList without realization coord."""
    cube1 = read.read_cube("tests/test_data/ensemble_emX1.nc")
    cube2 = read.read_cube("tests/test_data/ensemble_emX2.nc")
    cubes = iris.cube.CubeList([cube1, cube2])
    merged_cubes = read._merge_cubes_check_ensemble(cubes)
    assert cubes != merged_cubes
    assert len(merged_cubes) == 1
    assert merged_cubes[0].coord("realization").points[0] == 1
    assert merged_cubes[0].coord("realization").points[1] == 2


def test_read_cubes_verify_comparison_base():
    """Read two paths for cubes, and check only the first is marked as base."""
    paths = [
        "tests/test_data/air_temp.nc",  # UM 11.9
        "tests/test_data/exeter_em01.nc",  # UM 13.0
    ]
    cubes = read.read_cubes(paths)
    for cube in cubes.extract(iris.AttributeConstraint(um_version="11.9")):
        assert cube.attributes["cset_comparison_base"] == 1
    for cube in cubes.extract(iris.AttributeConstraint(um_version="13.0")):
        assert "cset_comparison_base" not in cube.attributes


def test_read_cubes_incorrect_number_of_model_names():
    """Error raised when number of models names doesn't match number of paths."""
    with pytest.raises(
        ValueError,
        match=r"The number of model names \(2\) should equal the number of paths given \(1\)\.",
    ):
        read.read_cubes(
            "tests/test_data/air_temp.nc", model_names=["Model 1", "Model 2"]
        )


def test_read_cube():
    """Returns a Cube rather than CubeList."""
    from CSET.operators import constraints

    # Rotated [grid_latitude, grid_longitude] example file
    cube = read.read_cube(
        "tests/test_data/air_temp.nc",
        constraint=constraints.generate_cell_methods_constraint([]),
    )
    assert isinstance(cube, iris.cube.Cube)
    # Global [latitude, longitude] example file
    cube = read.read_cube(
        "tests/test_data/air_temperature_global.nc",
        constraint=constraints.generate_cell_methods_constraint([]),
    )
    assert isinstance(cube, iris.cube.Cube)

    # Regional [latitude, longitude] example file
    cube = read.read_cube(
        "tests/test_data/air_temperature_lat_lon.nc",
        constraint=constraints.generate_cell_methods_constraint([]),
    )
    assert isinstance(cube, iris.cube.Cube)

    # Regional [lat, lon] example across dateline
    cube = read.read_cube(
        "tests/test_data/air_temperature_dateline.nc",
        constraint=constraints.generate_cell_methods_constraint([]),
    )
    assert isinstance(cube, iris.cube.Cube)


def test_read_cube_unconstrained():
    """Error for multiple cubes read."""
    with pytest.raises(ValueError):
        read.read_cube("tests/test_data/air_temp.nc")


def test_read_cube_merge_concatenate():
    """Cubes are combined after callbacks have been applied."""
    cube = read.read_cube("tests/test_data/concat_after_fix_[12].nc")
    assert isinstance(cube, iris.cube.Cube)


def test_load_model_add_model_name():
    """Model name correctly added when given."""
    cubes = read._load_model("tests/test_data/air_temp.nc", "Test", None)
    for cube in cubes:
        assert cube.attributes["model_name"] == "Test"


def _write_qc_file(path, flags):
    """Write a netCDF file with a data variable and its qc_flag companion."""
    time = iris.coords.DimCoord(
        np.arange(len(flags), dtype="float64"),
        standard_name="time",
        units="hours since 1970-01-01",
    )
    data = iris.cube.Cube(
        np.arange(1.0, len(flags) + 1),
        var_name="obs_var",
        standard_name="air_temperature",
        units="K",
        dim_coords_and_dims=[(time, 0)],
    )
    flag = iris.cube.Cube(
        np.array(flags, dtype="int8"),
        var_name="qc_flag_obs_var",
        long_name="Data quality flag",
        dim_coords_and_dims=[(time.copy(), 0)],
    )
    other = data.copy()
    other.var_name = "other_var"
    other.standard_name = "relative_humidity"
    other.units = "%"
    iris.save([data, flag, other], path)


def test_read_cubes_mask_qc_flags(tmp_path):
    """Only data with the requested flags is masked; suspect flags are kept."""
    file = tmp_path / "obs.nc"
    _write_qc_file(file, [1, 2, 6, 7, 8, 0])
    cubes = read.read_cubes(str(file), mask_qc_flags=[7, 8])
    cube = cubes.extract_cube("air_temperature")
    assert np.ma.getmaskarray(cube.data).tolist() == [False] * 3 + [True] * 2 + [False]
    # A variable without a flag is untouched.
    humidity = cubes.extract_cube("relative_humidity")
    assert not np.ma.getmaskarray(humidity.data).any()


def test_read_cubes_qc_flags_not_masked_by_default(tmp_path):
    """Without mask_qc_flags nothing is masked."""
    file = tmp_path / "obs.nc"
    _write_qc_file(file, [1, 7, 8])
    cube = read.read_cubes(str(file)).extract_cube("air_temperature")
    assert not np.ma.getmaskarray(cube.data).any()


def test_read_cubes_remove_duplicates(tmp_path):
    """Overlapping constraints load a cube twice; remove_duplicates drops the copy."""
    file = tmp_path / "obs.nc"
    _write_qc_file(file, [1, 2, 3])
    constraint = ["air_temperature", "air_temperature"]
    duplicated = read.read_cubes(str(file), constraint=constraint)
    assert duplicated.extract_cube("air_temperature").ndim == 2
    unique = read.read_cubes(str(file), constraint=constraint, remove_duplicates=True)
    assert unique.extract_cube("air_temperature").ndim == 1


def test_check_input_files_direct_path(tmp_path):
    """Get a iterable of a single file from a direct path as a string."""
    file_path = tmp_path / "file"
    file_path.touch()
    string_path = str(file_path)
    actual = read._check_input_files(string_path)
    expected = [file_path]
    assert actual == expected


def test_check_input_files_direct_path_glob(tmp_path):
    """Get a iterable of files from a direct path containing a glob pattern."""
    file1_path = tmp_path / "file1"
    file2_path = tmp_path / "file2"
    file1_path.touch()
    file2_path.touch()
    glob_path = f"{tmp_path}/file*"
    actual = read._check_input_files(glob_path)
    expected = [file1_path, file2_path]
    assert actual == expected


def test_check_input_files_direct_path_match_glob_like_file(tmp_path):
    """Get a iterable of a single file from a glob-like direct path."""
    file1_path = tmp_path / "file1"
    glob_like_path = tmp_path / "file*"
    file1_path.touch()
    glob_like_path.touch()
    actual = read._check_input_files(str(glob_like_path))
    expected = [glob_like_path]
    assert actual == expected


def test_check_input_files_input_directory(tmp_path):
    """Get a iterable of files in an input directory."""
    file1_path = tmp_path / "file1"
    file2_path = tmp_path / "file2"
    file1_path.touch()
    file2_path.touch()
    actual = read._check_input_files(str(tmp_path))
    expected = [file1_path, file2_path]
    assert actual == expected


def test_check_input_files_invalid_path(tmp_path):
    """Error when path doesn't exist."""
    file_path = str(tmp_path / "file")
    with pytest.raises(FileNotFoundError):
        read._check_input_files(file_path)


def test_check_input_files_no_file_in_directory(tmp_path):
    """Error when input directory doesn't contain any files."""
    with pytest.raises(FileNotFoundError):
        read._check_input_files(str(tmp_path))


def test_get_version_and_key(tmp_path):
    """Only retain highest version of potential paths identified."""
    """Extract version and parent path, excluding version directories."""
    test_cases = [
        ("v1/qrparm.mask", 1, ()),
        ("v9/qrparm.mask", 9, ()),
        ("v10/qrparm.mask", 10, ()),
        ("v123/qrparm.mask", 123, ()),
        ("subdir/v12/qrparm.mask", 12, ("subdir",)),
        ("subdir/qrparm.mask", None, ("subdir",)),
        ("v0/qrparm.mask", None, ("v0",)),
        ("v01/qrparm.mask", None, ("v01",)),
        ("v2/subdir/v10/qrparm.mask", 10, ("subdir",)),
    ]

    for path, expected_version, expected_parts in test_cases:
        fname = tmp_path / path
        fname.parent.mkdir(parents=True, exist_ok=True)
        fname.touch()

        version, key = read._get_version_and_key(fname)

        assert version == expected_version
        assert key == tuple(tmp_path.parts) + expected_parts


def test_check_ancillary_keep_highest_version_directory(tmp_path):
    """Only the highest vN directory should be retained."""
    (tmp_path / "v1").mkdir()
    (tmp_path / "v2").mkdir()

    old_file = tmp_path / "v1" / "qrparm.mask"
    new_file = tmp_path / "v2" / "qrparm.mask"

    old_file.touch()
    new_file.touch()

    result = read._check_ancillary_path(str(tmp_path))

    assert str(new_file) in result
    assert str(old_file) not in result


def test_check_ancillary_keep_latest_modified_duplicate(tmp_path):
    """Newest duplicate ancillary file should win."""
    (tmp_path / "old").mkdir()
    (tmp_path / "new").mkdir()

    old_file = tmp_path / "old" / "qrparm.mask"
    new_file = tmp_path / "new" / "qrparm.mask"

    old_file.touch()
    new_file.touch()

    os.utime(old_file, (1, 1))
    os.utime(new_file, (2, 2))

    result = read._check_ancillary_path(str(tmp_path))
    assert result == [str(new_file)]


def test_check_ancillary_prefer_veg_frac_urb2t(tmp_path):
    """urb2t should take precedence over veg.frac."""
    veg_frac = tmp_path / "qrparm.veg.frac"
    urb2t = tmp_path / "qrparm.veg.frac.urb2t"

    veg_frac.touch()
    urb2t.touch()

    result = read._check_ancillary_path(str(tmp_path))
    assert str(urb2t) in result
    assert str(veg_frac) not in result


def test_um_normalise_callback_rename_stash(cube):
    """Correctly translate from STASH to LFRic variable name."""
    read._um_normalise_callback(cube)
    actual = cube.long_name
    expected = "temperature_at_screen_level"
    assert actual == expected


def test_um_normalise_callback_missing_entry(cube, caplog):
    """Warning when STASH dictionary doesn't contain stash."""
    cube.attributes["STASH"] = "m00s00i000"
    read._um_normalise_callback(cube)
    _, level, message = caplog.record_tuples[0]
    assert level == logging.WARNING


def test_lfric_normalise_callback_sort_stash(cube):
    """Correctly sort STASH code lists."""
    cube.attributes["um_stash_source"] = "['m01s03i025', 'm01s00i025']"
    read._lfric_stash_source_callback(cube)
    actual = cube.attributes["um_stash_source"]
    expected = "['m01s00i025', 'm01s03i025']"
    assert actual == expected


def test_read_cubes_no_unwanted_attrs(cube):
    """Correctly remove unneeded attributes."""
    cube.attributes["uuid"] = "87096862-89c3-4749-9c6c-0be91c2a7954"
    cube.attributes["timeStamp"] = "2024-May-20 12:29:21 GMT"
    cube.coord("time").attributes["time_origin"] = "2024-May-20 12:29:21 GMT"
    read._clean_unwanted_cube_attributes(cube)
    assert "uuid" not in cube.attributes
    assert "timeStamp" not in cube.attributes
    assert "time_origin" not in cube.coord("time").attributes


def test_lfric_time_coord_fix_callback():
    """Correctly convert time from AuxCoord to DimCoord."""
    time_coord = iris.coords.AuxCoord([0, 1, 2], standard_name="time")
    cube = iris.cube.Cube([0, 0, 0], aux_coords_and_dims=[(time_coord, 0)])
    read._lfric_time_coord_fix_callback(cube)
    assert isinstance(cube.coord("time"), iris.coords.DimCoord)
    assert cube.coord_dims("time") == (0,)


def test_lfric_time_coord_fix_callback_scalar_time():
    """Correctly convert time from AuxCoord to DimCoord for scalar time."""
    length_coord = iris.coords.DimCoord([0, 1, 2], var_name="length")
    time_coord = iris.coords.AuxCoord([0], standard_name="time")
    cube = iris.cube.Cube([0, 0, 0], aux_coords_and_dims=[(length_coord, 0)])
    cube.add_aux_coord(time_coord)
    read._lfric_time_coord_fix_callback(cube)
    assert isinstance(cube.coord("time"), iris.coords.AuxCoord)
    assert cube.coord_dims("time") == ()


def test_lfric_time_coord_fix_callback_no_time():
    """Don't do anything if no time coordinate present."""
    length_coord = iris.coords.DimCoord([0, 1, 2], var_name="length")
    cube = iris.cube.Cube([0, 0, 0], aux_coords_and_dims=[(length_coord, 0)])
    read._lfric_time_coord_fix_callback(cube)
    assert len(cube.coords("time")) == 0


def test_pressure_coord_name_fix_callback(transect_source_cube):
    """Check that pressure_level is renamed to pressure if it exists."""
    cube = transect_source_cube.copy()
    cube.coord("pressure").rename("pressure_level")
    read._fix_pressure_coord_callback(cube)
    assert "pressure" in [coord.name() for coord in cube.coords()]


def test_pressure_coord_unit_fix_callback(transect_source_cube):
    """Check that pressure level units are hPa."""
    cube = transect_source_cube.copy()
    cube.coord("pressure").convert_units("Pa")
    read._fix_pressure_coord_callback(cube)
    assert str(cube.coord("pressure").units) == "hPa"
    assert cube.coord("pressure").points[0] == 100


def test_fix_um_radtime(cube):
    """Check times that are N minute past are rounded to the whole hour."""
    # Offset times by one minute.
    time_coord = cube.coord("time")
    times = time_coord.units.num2pydate(time_coord.points) + datetime.timedelta(
        minutes=1
    )
    time_coord.points = time_coord.units.date2num(times)
    # Check all times are offset.
    for time in times:
        assert time.minute == 1
    # Also offset forecast_period by one minute.
    cube.coord("forecast_period").points += 1.0 / 60.0

    # Give cube a radiation STASH code.
    cube.attributes["STASH"] = "m01s01i208"

    # Apply fix.
    read._fix_um_radtime(cube)

    # Ensure radiation times are fixed.
    rad_time_coord = cube.coord("time")
    rad_times = rad_time_coord.units.num2pydate(rad_time_coord.points)
    # Check all times are fixed.
    assert rad_times[0] == datetime.datetime(2022, 9, 21, 3, 0)
    for time in rad_times:
        assert time.minute == 0

    # Ensure radiation forecast_period values are fixed.
    rad_time_coord = cube.coord("forecast_period")
    # Check all times are fixed.
    assert rad_time_coord.points[0] == 0
    for time in rad_time_coord.points:
        assert time.dtype == int


def test_fix_um_radtime_posthour_no_fp(cube):
    """Check times that are 1 minute past are rounded, if no forecast_period."""
    # Offset times by one minute.
    time_coord = cube.coord("time")
    times = time_coord.units.num2pydate(time_coord.points) + datetime.timedelta(
        minutes=1
    )
    time_coord.points = time_coord.units.date2num(times)
    # Check all times are offset.
    for time in times:
        assert time.minute == 1
    # Remove forecast_period from input cube.
    cube.remove_coord("forecast_period")

    # Give cube a radiation STASH code.
    cube.attributes["STASH"] = "m01s01i208"

    # Apply fix.
    read._fix_um_radtime(cube)

    # Ensure radiation times are fixed.
    rad_time_coord = cube.coord("time")
    rad_times = rad_time_coord.units.num2pydate(rad_time_coord.points)
    # Check all times are fixed.
    assert rad_times[0] == datetime.datetime(2022, 9, 21, 3, 0)
    for time in rad_times:
        assert time.minute == 0
        assert time.second == 0


def test_fix_um_radtime_seconds(cube):
    """Check times that are N minute past are rounded to the whole hour."""
    # Offset times by 50 seconds.
    time_coord = cube.coord("time")
    times = time_coord.units.num2pydate(time_coord.points) + datetime.timedelta(
        seconds=50
    )
    time_coord.points = time_coord.units.date2num(times)
    # Check all times are offset.
    for time in times:
        assert time.second == 50

    # Give cube a radiation STASH code.
    cube.attributes["STASH"] = "m01s01i208"

    # Apply fix.
    read._fix_um_radtime(cube)

    # Ensure radiation times are fixed.
    rad_time_coord = cube.coord("time")
    rad_times = rad_time_coord.units.num2pydate(rad_time_coord.points)
    # Check all times are fixed.
    assert rad_times[0] == datetime.datetime(2022, 9, 21, 3, 0)
    for time in rad_times:
        assert time.minute == 0
        assert time.second == 0


def test_fix_um_radtime_skip_non_radiation(cube):
    """Check non-radiation times are NOT fixed."""
    # Offset times by one minute.
    time_coord = cube.coord("time")
    times = time_coord.units.num2pydate(time_coord.points) + datetime.timedelta(
        minutes=1
    )
    time_coord.points = time_coord.units.date2num(times)
    # Check all times are offset.
    for time in times:
        assert time.minute == 1

    # Apply fix.
    read._fix_um_radtime(cube)

    # Ensure that non-radiation cubes are unchanged.
    non_rad_time_coord = cube.coord("time")
    non_rad_times = non_rad_time_coord.units.num2pydate(non_rad_time_coord.points)
    for nrt, t in zip(non_rad_times, times, strict=True):
        assert nrt == t


def test_fix_um_radtime_skip_non_offset(cube):
    """Check radiation times NOT offset by 1 minute are not fixed."""
    time_coord = cube.coord("time")
    times = time_coord.units.num2pydate(time_coord.points)
    # Check all times are not offset.
    for time in times:
        assert time.minute == 0

    # Give cube a radiation STASH code.
    cube.attributes["STASH"] = "m01s01i208"

    # Apply fix.
    read._fix_um_radtime(cube)

    # Ensure that non-offset cubes are unchanged.
    non_offset_time_coord = cube.coord("time")
    non_offset_times = non_offset_time_coord.units.num2pydate(
        non_offset_time_coord.points
    )
    for nt, t in zip(non_offset_times, times, strict=True):
        assert nt == t


def test_fix_um_radtime_no_time_coordinate():
    """Check cubes without time coordinates are skipped without error."""
    # Create a cube with no time coordinate.
    cube = iris.cube.Cube([0], var_name="data")
    # Apply fix.
    read._fix_um_radtime(cube)
    # Check unchanged.
    assert cube == iris.cube.Cube([0], var_name="data")


def test_fix_um_radtime_prehour(cube):
    """Check times that are 1 minute ahead are rounded to the whole hour."""
    # Offset times by one minute.
    time_coord = cube.coord("time")
    times = time_coord.units.num2pydate(time_coord.points) - datetime.timedelta(
        minutes=1
    )
    time_coord.points = time_coord.units.date2num(times)
    # Check all times are offset.
    for time in times:
        assert time.minute == 59
    # Offset forecast_period by one minute.
    cube.coord("forecast_period").points -= 1.0 / 60.0

    # Give cube a radiation STASH code.
    cube.attributes["STASH"] = "m01s01i207"

    # Apply fix.
    read._fix_um_radtime(cube)

    # Ensure radiation times are fixed.
    rad_time_coord = cube.coord("time")
    rad_times = rad_time_coord.units.num2pydate(rad_time_coord.points)
    # Check all times are fixed.
    assert rad_times[0] == datetime.datetime(2022, 9, 21, 3, 0)
    for time in rad_times:
        assert time.minute == 0

    # Ensure radiation forecast_periods are fixed.
    rad_time_coord = cube.coord("forecast_period")
    # Check all times are fixed.
    assert rad_time_coord.points[0] == 0
    for time in rad_time_coord.points:
        assert time.dtype == int


def test_fix_um_radtime_prehour_no_fp(cube):
    """Check times that are 1 minute ahead are rounded, without forecast_period."""
    # Offset times by one minute.
    time_coord = cube.coord("time")
    times = time_coord.units.num2pydate(time_coord.points) - datetime.timedelta(
        minutes=1
    )
    time_coord.points = time_coord.units.date2num(times)
    # Check all times are offset.
    for time in times:
        assert time.minute == 59
    # Remove forecast_period from input.
    cube.remove_coord("forecast_period")

    # Give cube a radiation STASH code.
    cube.attributes["STASH"] = "m01s01i207"

    # Apply fix.
    read._fix_um_radtime(cube)

    # Ensure radiation times are fixed.
    rad_time_coord = cube.coord("time")
    rad_times = rad_time_coord.units.num2pydate(rad_time_coord.points)
    # Check all times are fixed.
    assert rad_times[0] == datetime.datetime(2022, 9, 21, 3, 0)
    for time in rad_times:
        assert time.minute == 0


def test_fix_um_radtime_prehour_seconds(cube):
    """Check times that are 58.50 minutes past are rounded to the whole hour."""
    # Offset times by one minute.
    time_coord = cube.coord("time")
    times = (
        time_coord.units.num2pydate(time_coord.points)
        - datetime.timedelta(minutes=1)
        - datetime.timedelta(seconds=10)
    )
    time_coord.points = time_coord.units.date2num(times)
    # Check all times are offset.
    for time in times:
        assert time.minute == 58
        assert time.second == 50

    # Give cube a radiation STASH code.
    cube.attributes["STASH"] = "m01s01i207"

    # Apply fix.
    read._fix_um_radtime(cube)

    # Ensure radiation times are fixed.
    rad_time_coord = cube.coord("time")
    rad_times = rad_time_coord.units.num2pydate(rad_time_coord.points)
    # Check all times are fixed.
    assert rad_times[0] == datetime.datetime(2022, 9, 21, 3, 0)
    for time in rad_times:
        assert time.minute == 0
        assert time.second == 0


def test_fix_um_radtime_prehour_skip_non_radiation(cube):
    """Check non-radiation times are NOT fixed."""
    # Offset times by one minute.
    time_coord = cube.coord("time")
    times = time_coord.units.num2pydate(time_coord.points) - datetime.timedelta(
        minutes=1
    )
    time_coord.points = time_coord.units.date2num(times)
    # Check all times are offset.
    for time in times:
        assert time.minute == 59

    # Apply fix.
    read._fix_um_radtime(cube)

    # Ensure that non-radiation cubes are unchanged.
    non_rad_time_coord = cube.coord("time")
    non_rad_times = non_rad_time_coord.units.num2pydate(non_rad_time_coord.points)
    for nrt, t in zip(non_rad_times, times, strict=True):
        assert nrt == t


def test_fix_cell_methods_lightning(cube):
    """Check cell_methods are adjusted."""
    # Add UM lightning STASH code.
    cube.attributes["STASH"] = "m01s21i104"
    # Set assumed time-averaged lightning diagnostic cell_method.
    cube.cell_methods = ()
    cube.add_cell_method(iris.coords.CellMethod("mean", coords="time"))
    # Apply fix.
    read._fix_cell_methods(cube)
    # Check sum cell method now applied to accumulated diagnostic.
    assert cube.cell_methods[0] == iris.coords.CellMethod(
        method="sum", coords=("time",), intervals=(), comments=()
    )


def test_fix_cell_methods_instantaneous(cube):
    """Check non aggregated inputs have CellMethod added."""
    # Remove any cell methods from input.
    cube.cell_methods = ()
    # Apply fix.
    read._fix_cell_methods(cube)
    # Check that output cell method is non-aggregated.
    assert cube.cell_methods == ()


def test_spatial_coord_auxcoord_callback():
    """Check that additional spatial aux coord grid_latitude gets added."""
    # This cube contains 'latitude' and 'longitude'
    cube = iris.load_cube("tests/test_data/transect_test_umpl.nc")
    read._fix_spatial_coords_callback(cube)
    assert (
        repr(cube.coords())
        == "[<DimCoord: time / (hours since 1970-01-01 00:00:00)  [...]  shape(2,)>, <DimCoord: pressure / (hPa)  [ 100., 150., ..., 950., 1000.]  shape(16,)>, <DimCoord: latitude / (degrees)  [-10.98, -10.94, ..., -10.82, -10.78]  shape(6,)>, <DimCoord: longitude / (degrees)  [19.02, 19.06, ..., 19.18, 19.22]  shape(6,)>, <DimCoord: forecast_reference_time / (hours since 1970-01-01 00:00:00)  [...]>, <AuxCoord: forecast_period / (hours)  [15., 18.]  shape(2,)>, <AuxCoord: grid_latitude / (degrees)  [-10.98, -10.94, ..., -10.82, -10.78]  shape(6,)>, <AuxCoord: grid_longitude / (degrees)  [19.02, 19.06, ..., 19.18, 19.22]  shape(6,)>]"
    )


def test_spatial_coord_not_exist_callback():
    """Check that spatial coord returns cube if cube does not contain spatial coordinates."""
    cube = iris.load_cube("tests/test_data/transect_test_umpl.nc")
    cube = cube[:, :, 0, 0]  # Remove spatial dimcoords
    read._fix_spatial_coords_callback(cube)
    assert (
        repr(cube.coords())
        == "[<DimCoord: time / (hours since 1970-01-01 00:00:00)  [...]  shape(2,)>, <DimCoord: pressure / (hPa)  [ 100., 150., ..., 950., 1000.]  shape(16,)>, <DimCoord: forecast_reference_time / (hours since 1970-01-01 00:00:00)  [...]>, <DimCoord: latitude / (degrees)  [-10.98]>, <DimCoord: longitude / (degrees)  [19.02]>, <AuxCoord: forecast_period / (hours)  [15., 18.]  shape(2,)>]"
    )


def test_spatial_coord_valid_bounds():
    """Check that spatial coord callback preserves valid bounds."""
    cube = iris.load_cube("tests/test_data/transect_test_umpl.nc")
    cube.coord("latitude").guess_bounds()
    cube.coord("longitude").guess_bounds()

    # Ensure valid input bounds are preserved
    read._fix_spatial_coords_callback(cube)
    assert cube.coord("latitude").has_bounds()
    assert cube.coord("longitude").has_bounds()


def test_no_spatial_coords_callback_existing_spatial_coords():
    """Check that same cube is returned when spatial coords are actually present."""
    cube = iris.load("tests/test_data/air_temp.nc")
    cube = cube[0]
    assert cube == read._fix_no_spatial_coords_callback(cube)


def test_no_spatial_coords_callback_vertical_no_geospatial_attribute():
    """Check that same cube is returned when spatial coords are actually present."""
    cube = iris.load_cube(
        "tests/test_data/air_temperature_vertical_profile_as_series.nc"
    )
    assert cube == read._fix_no_spatial_coords_callback(cube)


def test_no_spatial_coords_callback():
    """Check that same cube is returned when spatial coords are actually present."""
    cube = iris.load_cube("tests/test_data/cardington_air_temp_test.nc")
    read._fix_no_spatial_coords_callback(cube)
    # Assert lat and long coords are added.
    assert isinstance(cube.coord("latitude"), iris.coords.DimCoord)
    assert isinstance(cube.coord("longitude"), iris.coords.DimCoord)
    # Assert coords are expected coords.
    assert cube.coord("latitude").points[0] == 52.10438
    assert cube.coord("longitude").points[0] == -0.42286


def test_spatial_coord_invalid_bounds():
    """Check that spatial coord callback removes invalid bounds."""
    cube = iris.load_cube("tests/test_data/transect_test_umpl.nc")
    cube.coord("latitude").guess_bounds()
    cube.coord("longitude").guess_bounds()

    # Test non-physical bounds values to ensure bounds removed
    cube.coord("latitude").bounds = cube.coord("latitude").bounds + 50000.0
    read._fix_spatial_coords_callback(cube)
    assert not cube.coord("latitude").has_bounds()
    assert not cube.coord("longitude").has_bounds()


def test_lfric_time_callback_forecast_reference_time(slammed_lfric_cube):
    """Check that read callback creates an appropriate forecast_reference_time coord."""
    slammed_lfric_cube.remove_coord("forecast_reference_time")
    assert not slammed_lfric_cube.coords("forecast_reference_time")
    slammed_lfric_cube.coord("time").attributes["time_origin"] = "2022-01-01 00:00:00"

    read._lfric_time_callback(slammed_lfric_cube)

    ref_time_coord = slammed_lfric_cube.coord("forecast_reference_time")
    assert ref_time_coord.standard_name == "forecast_reference_time"
    assert ref_time_coord.long_name == "forecast_reference_time"
    assert ref_time_coord.var_name is None
    assert str(ref_time_coord.units) == "hours since 1970-01-01 00:00:00"
    assert all(ref_time_coord.points == [455832])


def test_lfric_time_callback_forecast_period(slammed_lfric_cube):
    """Check that read callback creates an appropriate forecast_period dimension."""
    slammed_lfric_cube.remove_coord("forecast_period")
    assert not slammed_lfric_cube.coords("forecast_period")

    read._lfric_time_callback(slammed_lfric_cube)

    fc_period_coord = slammed_lfric_cube.coord("forecast_period")
    assert fc_period_coord.standard_name == "forecast_period"
    assert fc_period_coord.long_name == "forecast_period"
    assert fc_period_coord.var_name is None
    assert str(fc_period_coord.units) == "hours"
    assert all(fc_period_coord.points == [1, 2, 3, 4, 5, 6])


def test_lfric_time_callback_hours(slammed_lfric_cube):
    """Check hours are set as forecast_period units."""
    slammed_lfric_cube.remove_coord("forecast_period")
    assert not slammed_lfric_cube.coords("forecast_period")
    slammed_lfric_cube.coord("time").convert_units("hours since 1970-01-01 00:00:00")

    read._lfric_time_callback(slammed_lfric_cube)

    fc_period_coord = slammed_lfric_cube.coord("forecast_period")
    assert str(fc_period_coord.units) == "hours"
    assert all(fc_period_coord.points == [1, 2, 3, 4, 5, 6])


def test_lfric_time_callback_unknown_units(slammed_lfric_cube, caplog):
    """Error when forecast_period units cannot be determined."""
    slammed_lfric_cube.remove_coord("forecast_period")
    assert not slammed_lfric_cube.coords("forecast_period")
    slammed_lfric_cube.coord("time").units = None

    with pytest.raises(iris.exceptions.UnitConversionError):
        read._lfric_time_callback(slammed_lfric_cube)
        _, level, message = caplog.record_tuples[0]
        assert level == logging.ERROR
        assert message == "Unrecognised base time unit: unknown"


def test_convert_precipitation_units(cube, caplog):
    """Test precipitation conversions prior to plotting."""
    cube.rename("surface_microphysical_rainfall_rate")
    # Check unit conversion
    cube.units = "kg m-2 s-1"
    with caplog.at_level(logging.DEBUG):
        cube = read._convert_cube_units_callback(cube)
    _, level, message = caplog.record_tuples[0]
    assert level == logging.DEBUG
    assert message == "Converting precipitation rate units from kg m-2 s-1 to mm hr-1"
    assert cube.units == "mm hr-1"


def test_convert_precipitation_no_units(cube):
    """Test precipitation conversions prior to plotting."""
    # Check no processing for non-expected units
    cube.rename("surface_microphysical_rainfall_rate")
    cube.units = "unknown"
    assert cube.units == "unknown"


def test_convert_precipitation_amount_units(cube, caplog):
    """Test precipitation conversions prior to plotting."""
    cube.rename("surface_microphysical_rainfall_amount")
    # Check unit conversion
    cube.units = "kg m-2"
    with caplog.at_level(logging.DEBUG):
        cube = read._convert_cube_units_callback(cube)
    _, level, message = caplog.record_tuples[0]
    assert level == logging.DEBUG
    assert message == "Converting precipitation amount units from kg m-2 to mm"
    assert cube.units == "mm"


def test_convert_visibility_units():
    """Test visibility units conversions prior to plotting."""
    cube = iris.cube.Cube(
        np.array([1000, 2000, 3000]), standard_name="visibility_in_air", units="m"
    )
    cube = read._convert_cube_units_callback(cube)
    assert cube.units == "km"
    assert np.allclose(cube.data, np.array([1, 2, 3]))


def test_cardington_belfort_visibility_values_are_already_km():
    """Correct the Cardington Belfort units metadata without scaling its data."""
    values = np.array([3.558, 17.33379])
    cube = iris.cube.Cube(values.copy(), var_name="visibility_belfort_2m", units="m")

    cube = read._convert_cube_units_callback(cube)

    assert cube.units == "km"
    assert np.allclose(cube.data, values)


def test_convert_visibility_no_units(cube):
    """Check no processing for unexpected units in visibility conversions."""
    cube = iris.cube.Cube(
        np.array([1000, 2000, 3000]), standard_name="visibility_in_air", units="unknown"
    )
    assert cube.units == "unknown"


def test_fix_lfric_cloud_base_altitude():
    """Check that lfric cloud_base_altitude callback applies mask."""
    cube = iris.cube.Cube(np.arange(151) + 10.0, long_name="cloud_base_altitude")
    assert np.max(cube.data) == 160.0
    assert not np.ma.is_masked(cube.data)
    # Apply fix callback to mask > 144kft.
    read._fix_lfric_cloud_base_altitude(cube)
    assert np.nanmax(cube.data) == 144.0
    assert np.ma.is_masked(cube.data)


def test_fix_lfric_cloud_base_altitude_non_cloud_var():
    """Check that lfric cloud_base_altitude callback has no impact on other variables."""
    cube = iris.cube.Cube(np.arange(151), long_name="air_temperature")
    assert np.max(cube.data) == 150.0
    assert not np.ma.is_masked(cube.data)
    # Apply fix callback, but requiring no changes to cube.
    read._fix_lfric_cloud_base_altitude(cube)
    assert np.max(cube.data) == 150.0
    assert not np.ma.is_masked(cube.data)


def test_normalise_var0_varname(model_level_cube):
    """Check that read callback renames the model level var name."""
    model_level_cube.coord("model_level_number").var_name = "model_level_number_0"
    read._normalise_var0_varname(model_level_cube)
    assert model_level_cube.coord("model_level_number").var_name == "model_level_number"


def test_lfric_forecast_period_standard_name_callback(cube):
    """Ensure forecast period coordinates have a standard name."""
    cube.coord("forecast_period").standard_name = None
    read._lfric_forecast_period_callback(cube)
    assert cube.coord("forecast_period").standard_name == "forecast_period"


def test_lfric_forecast_period_convert_units_callback(cube):
    """Ensure forecast period coordinates have a standard name."""
    cube.coord("forecast_period").convert_units("seconds")
    assert cube.coord("forecast_period").units == "seconds"
    read._lfric_forecast_period_callback(cube)
    assert cube.coord("forecast_period").units == "hours"


def test_remove_cset_comparison_base_attribute_callback():
    """Ensure ``cset_comparison_base`` attribute is removed."""
    cube = iris.cube.Cube(shape=(1,), attributes={"cset_comparison_base": 1})
    read._remove_cset_comparison_base_attribute_callback(cube)
    assert "cset_comparison_base" not in cube.attributes


def test_read_cubes_extract_cells():
    """Read cube and ensure appropriate number of cells are trimmed from domain edges."""
    cube = read.read_cubes(
        "tests/test_data/air_temperature_1000_hpa_level_histogram_plot.nc"
    )[0]
    assert cube.shape == (420, 380)

    # Test not trimming any cells.
    cube_full = read.read_cubes(
        "tests/test_data/air_temperature_1000_hpa_level_histogram_plot.nc",
        subarea_type="gridcells",
        subarea_extent=[0, 0, 0, 0],
    )[0]
    assert cube_full.shape == (420, 380)

    # Test trimming same number of grid points in all directions
    cube_all = read.read_cubes(
        "tests/test_data/air_temperature_1000_hpa_level_histogram_plot.nc",
        subarea_type="gridcells",
        subarea_extent=[10, 10, 10, 10],
    )[0]
    assert cube_all.shape == (400, 360)
    assert round(cube_all.data[0, 0], 2) == round(cube.data[10, 10], 2)
    assert round(cube_all.data[-1, -1], 2) == round(cube.data[409, 369], 2)

    # Test trimming lower and upper edges only
    cube_tb = read.read_cubes(
        "tests/test_data/air_temperature_1000_hpa_level_histogram_plot.nc",
        subarea_type="gridcells",
        subarea_extent=[15, 0, 15, 0],
    )[0]
    assert cube_tb.shape == (390, 380)
    assert round(cube_tb.data[0, 0], 2) == round(cube.data[15, 0], 2)
    assert round(cube_tb.data[-1, -1], 2) == round(cube.data[389, 379], 2)

    # Test trimming left and right edges only
    cube_lr = read.read_cubes(
        "tests/test_data/air_temperature_1000_hpa_level_histogram_plot.nc",
        subarea_type="gridcells",
        subarea_extent=[0, 15, 0, 15],
    )[0]
    assert cube_lr.shape == (420, 350)
    assert round(cube_lr.data[0, 0], 2) == round(cube.data[0, 15], 2)
    assert round(cube_lr.data[-1, -1], 2) == round(cube.data[419, 364], 2)

    # Test trimming lower-side only
    cube_lo = read.read_cubes(
        "tests/test_data/air_temperature_1000_hpa_level_histogram_plot.nc",
        subarea_type="gridcells",
        subarea_extent=[100, 0, 0, 0],
    )[0]
    assert cube_lo.shape == (320, 380)
    assert round(cube_lo.data[0, 0], 2) == round(cube.data[100, 0], 2)
    assert round(cube_lo.data[-1, -1], 2) == round(cube.data[419, 379], 2)


def test_read_cubes_extract_subarea():
    """Read cube and ensure appropriate subarea is extracted."""
    # All cubes are on same grid, and vary by cell method.
    cube = read.read_cubes("tests/test_data/air_temp.nc")[0]
    assert cube.coord("grid_latitude").coord_system == iris.coord_systems.RotatedGeogCS(
        37.5, 177.5, ellipsoid=iris.coord_systems.GeogCS(6371229.0)
    )
    assert round(cube.coord("grid_latitude").points[0], 2) == -3.76
    assert round(cube.coord("grid_latitude").points[-1], 2) == 7.04
    assert round(cube.coord("grid_longitude").points[0], 2) == -5.06
    assert round(cube.coord("grid_longitude").points[-1], 2) == 3.04

    # Now load the cube and extract model relative latitude bound -2 to 0, and
    # longitude bound -2 to 0 The data is coarse, so the intersection will bring
    # the nearest grid point to the cutout, hence edge coordinates do not match
    # bounds.
    cube_mr = read.read_cubes(
        "tests/test_data/air_temp.nc",
        subarea_type="modelrelative",
        subarea_extent=[-2, 0, -2, 0],
    )[0]

    # Repeat for real world coordinates, using latitude bound 50.5 to 52.5 and
    # longitude bound -4.5 to -2.5 We know from above the rotated pole is 37.5N,
    # so we need to add 52.5 to the model relative latitudes to extract the same
    # latitude band.
    cube_rw = read.read_cubes(
        "tests/test_data/air_temp.nc",
        subarea_type="realworld",
        subarea_extent=[50.5, 52.5, -4.5, -2.5],
    )[0]

    # Compare the latitude coordinates to check its extracted same region. We
    # use latitude as there is little difference in spacing from the equator to
    # pole, but longitude varies (converges to zero at pole).
    assert np.array_equal(
        cube_mr.coord("grid_latitude").points, cube_rw.coord("grid_latitude").points
    )
    # Check we actually extracted an area.
    assert not np.array_equal(
        cube_rw.coord("grid_latitude").points, cube.coord("grid_latitude").points
    )


def test_read_cubes_extract_subarea_latlon():
    """Read cube with latlon coord and ensure appropriate subarea is extracted."""
    # Read in global test data
    cube = read.read_cubes("tests/test_data/air_temperature_global.nc")[0]
    assert cube.coord("latitude").coord_system == iris.coord_systems.GeogCS(6371229.0)

    # Cutout real world coordinates, using latitude bound -30.0 to 30.0 and
    # longitude bound -60 to -55 [300.0 - 305.0].
    # Note original cube has latitude 0-360., with end points 354.445, 358.664
    cube_rw = read.read_cubes(
        "tests/test_data/air_temperature_global.nc",
        subarea_type="realworld",
        subarea_extent=[-30.0, 30.0, -60.0, -55.0],
    )[0]
    assert isinstance(cube_rw, iris.cube.Cube)

    # Compare the latitude coordinates to check it has extracted same region. We
    # use latitude as there is little difference in spacing from the equator to
    # pole, but longitude varies (converges to zero at pole).
    assert not np.array_equal(
        cube_rw.coord("latitude").points, cube.coord("latitude").points
    )

    # Ensure extracted regions have required coordinates
    assert round(cube_rw.coord("latitude").points[0], 2) == -28.08
    assert round(cube_rw.coord("latitude").points[-1], 2) == 28.17
    assert np.size(cube_rw.coord("longitude")) == 1
    assert round(cube_rw.coord("longitude").points[0], 2) == -56.18


def test_read_cubes_extract_subarea_latlon_wrap_lons():
    """Read cube with latlon coord and ensure appropriate subarea is extracted."""
    # Read in global test data
    cube = read.read_cubes("tests/test_data/air_temperature_global.nc")[0]
    assert cube.coord("latitude").coord_system == iris.coord_systems.GeogCS(6371229.0)

    # Cutout real world coordinates, using latitude bound -30.0 to 30.0 and
    # longitude bound 300 to 305 [-60 to -55].
    # Note original cube has latitude 0-360., with end points 354.445, 358.664
    cube_rw = read.read_cubes(
        "tests/test_data/air_temperature_global.nc",
        subarea_type="realworld",
        subarea_extent=[-30.0, 30.0, 300.0, 305.0],
    )[0]
    assert isinstance(cube_rw, iris.cube.Cube)

    # Compare the latitude coordinates to check it has extracted same region. We
    # use latitude as there is little difference in spacing from the equator to
    # pole, but longitude varies (converges to zero at pole).
    assert not np.array_equal(
        cube_rw.coord("latitude").points, cube.coord("latitude").points
    )

    # Ensure extracted regions have required coordinates
    assert round(cube_rw.coord("latitude").points[0], 2) == -28.08
    assert round(cube_rw.coord("latitude").points[-1], 2) == 28.17
    assert np.size(cube_rw.coord("longitude")) == 1
    assert round(cube_rw.coord("longitude").points[0], 2) == -56.18


def test_read_cubes_extract_subarea_outside_bounds():
    """Read cube requesting subarea outside +/-180 and wrap request within bounds."""
    cube = read.read_cubes("tests/test_data/air_temperature_global.nc")[0]
    cube_rw = read.read_cubes(
        "tests/test_data/air_temperature_global.nc",
        subarea_type="realworld",
        subarea_extent=[-30.0, 30.0, -544.5, -542.5],
    )[0]
    assert isinstance(cube_rw, iris.cube.Cube)

    # Compare the latitude coordinates to check it has extracted same region. We
    # use latitude as there is little difference in spacing from the equator to
    # pole, but longitude varies (converges to zero at pole).
    assert not np.array_equal(
        cube_rw.coord("latitude").points, cube.coord("latitude").points
    )

    # Ensure extracted region has required coordinates
    # Requesting -544.5 to -542.5 equates to 175.5 to 177.5 in +/-180 range.
    assert round(cube_rw.coord("latitude").points[0], 2) == -28.08
    assert round(cube_rw.coord("latitude").points[-1], 2) == 28.17
    assert np.size(cube_rw.coord("longitude")) == 1
    assert round(cube_rw.coord("longitude").points[0], 2) == 177.26


def test_read_cubes_extract_subarea_dateline():
    """Read cube with latlon coord across dateline and ensure appropriate subarea is extracted."""
    cube = read.read_cubes("tests/test_data/air_temperature_dateline.nc")[0]
    assert cube.coord("latitude").coord_system == iris.coord_systems.GeogCS(6371229.0)

    # Cutout real world coordinates, using latitude bound -40.0 to -35.0 and
    # longitude bound 175.0 to 181.0
    cube_rw = read.read_cubes(
        "tests/test_data/air_temperature_dateline.nc",
        subarea_type="realworld",
        subarea_extent=[-40.0, -35.0, 175.0, 181.0],
    )[0]
    assert isinstance(cube_rw, iris.cube.Cube)

    # Compare the longitude coordinates to check it has extracted a region.
    assert not np.array_equal(
        cube_rw.coord("latitude").points, cube.coord("latitude").points
    )

    # Ensure extracted region has required coordinates
    assert round(cube_rw.coord("latitude").points[0], 2) == -39.83
    assert round(cube_rw.coord("latitude").points[-1], 2) == -35.24
    assert round(cube_rw.coord("longitude").points[0], 2) == -184.83
    assert round(cube_rw.coord("longitude").points[-1], 2) == -179.16


def test_read_cubes_extract_subarea_dateline_wrapping():
    """Read cube with latlon coord across dateline and ensure appropriate subarea is extracted."""
    cube = read.read_cubes("tests/test_data/air_temperature_dateline.nc")[0]
    assert cube.coord("latitude").coord_system == iris.coord_systems.GeogCS(6371229.0)

    # Cutout real world coordinates, using latitude bound -40.0 to -35.0 and
    # longitude bound -185.0 to -179.0
    cube_rw = read.read_cubes(
        "tests/test_data/air_temperature_dateline.nc",
        subarea_type="realworld",
        subarea_extent=[-40.0, -35.0, -185.0, -179.0],
    )[0]
    assert isinstance(cube_rw, iris.cube.Cube)

    # Compare the longitude coordinates to check it has extracted a region.
    assert not np.array_equal(
        cube_rw.coord("latitude").points, cube.coord("latitude").points
    )

    # Ensure extracted region has required coordinates
    assert round(cube_rw.coord("latitude").points[0], 2) == -39.83
    assert round(cube_rw.coord("latitude").points[-1], 2) == -35.24
    assert round(cube_rw.coord("longitude").points[0], 2) == -184.83
    assert round(cube_rw.coord("longitude").points[-1], 2) == -179.16


def test_read_cubes_outofbounds_subarea():
    """Ensure correct failure if subarea outside cube extent."""
    with pytest.raises(
        ValueError,
        match=r"Region cutout error. Check and update SUBAREA_EXTENT."
        "Cutout region requested should be contained within data area. "
        "Also check if cutout region requested is smaller than input grid spacing.",
    ):
        read.read_cubes(
            "tests/test_data/air_temp.nc",
            subarea_type="realworld",
            subarea_extent=[-5.5, 5.5, -125.5, 125.5],
        )[0]

    with pytest.raises(
        ValueError,
        match=r"Region cutout error. Check and update SUBAREA_EXTENT."
        "Cutout region requested should be contained within data area. "
        "Also check if cutout region requested is smaller than input grid spacing.",
    ):
        read.read_cubes(
            "tests/test_data/air_temperature_dateline.nc",
            subarea_type="realworld",
            subarea_extent=[-5.5, 5.5, -125.5, 125.5],
        )[0]


def test_read_cubes_unknown_subarea_method():
    """Ensure correct failure if invalid subarea method requested."""
    with pytest.raises(
        ValueError,
        match=r"('Unknown subarea_type:', 'any_old_method')",
    ):
        read.read_cubes(
            "tests/test_data/air_temp.nc",
            subarea_type="any_old_method",
            subarea_extent=[-5.5, 5.5, -125.5, 125.5],
        )[0]


def test_proleptic_gregorian_fix():
    """Ensure proleptic gregorian calendars are normalised to standard."""
    time_coord = iris.coords.DimCoord(
        [1, 2, 3],
        standard_name="time",
        units=cf_units.Unit(
            "hours since 1970-01-01T00:00:00", calendar="proleptic_gregorian"
        ),
    )
    cube = iris.cube.Cube(
        [1, 2, 3], var_name="test", dim_coords_and_dims=[(time_coord, 0)]
    )
    assert cube.coord("time").units.calendar == "proleptic_gregorian"

    read._proleptic_gregorian_fix(cube)
    assert cube.coord("time").units.calendar == "standard"
    assert cube.coord("time").units.origin == "hours since 1970-01-01T00:00:00"


def test_fix_no_time_coords_callback(cube):
    """Check that a time scalar coordinate is added to a non-time-varying input."""
    cube = cube[0]
    cube.remove_coord("time")
    coord_names = [coord.name() for coord in cube.coords()]
    assert "time" not in coord_names

    cube = read._fix_no_time_coords_callback(cube)
    coord_names = [coord.name() for coord in cube.coords()]
    assert "time" in coord_names
    assert len(cube.coord("time").points) == 1
    assert cube.coord("time").units == "hours since 0001-01-01 00:00:00"


def test_normalise_longname(transect_source_cube):
    """Check that pressure varname is changed."""
    cube = transect_source_cube.copy()
    cube.rename = "air_temperature"
    read._normalise_longname(cube)
    assert cube.long_name == "temperature_at_pressure_levels"


def test_read_time_constraint_in_bounds():
    """Cubes can be selected with any time inside the bounds."""
    cubes = read.read_cubes(
        "tests/test_data/air_temp.nc",
        constraint=iris.Constraint(time=datetime.datetime(2022, 9, 21, 3, 0)),
    )

    for c in cubes:
        if c.coord("time").bounds is None:
            # Instantaneous field was loaded
            assert c.coord("time").as_string_arrays().points == ["2022-09-21 03:00:00"]
        else:
            # Time processed field was loaded even though its time doesn't match
            # since the constraint is inside time bounds
            assert c.coord("time").as_string_arrays().points == ["2022-09-21 03:30:00"]


def test_cell_methods_computes_time_bounds(cdl_to_cubes):
    """Only cubes with time processing have time bounds."""
    # NC file with missing time bounds and various methods
    cdl = """
    netcdf cell_methods_sample {
    dimensions:
        lat = 2, lon = 2, time = 2; bnds = 2;
    variables:
        float lat(lat), lon(lon), time(time);
        float lat_bnds(lat, bnds), lon_bnds(lon, bnds);
            lat:standard_name = "latitude";
            lat:bounds = "lat_bnds";
            lon:standard_name = "longitude";
            lon:bounds = "lon_bnds";
            time:standard_name = "time";
            time:units = "days since 2001-01-01";

        float time_instant(time, lat, lon);
        float time_point(time, lat, lon);
            time_point:cell_methods = "time: point";
        float time_mean(time, lat, lon);
            time_mean:cell_methods = "time: mean";
        float area_mean(time, lat, lon);
            area_mean:cell_methods = "area: mean";
        float all_mean(time, lat, lon);
            all_mean:cell_methods = "area: mean time: mean";
        float multi_mean(time, lat, lon);
            multi_mean:cell_methods = "area: time: mean";
    data:
        time = 1, 2;
        lat = 1, 2;
        lon = 1, 2;
        lat_bnds = 0.5, 1.5, 1.5, 2.5;
        lon_bnds = 0.5, 1.5, 1.5, 2.5;
    }
    """
    cubes = cdl_to_cubes(cdl)

    # Variables which should not have bounds
    assert cubes.extract_cube("time_instant").coord("time").bounds is None
    assert cubes.extract_cube("time_point").coord("time").bounds is None
    assert cubes.extract_cube("area_mean").coord("time").bounds is None

    # Variables which should have bounds
    assert cubes.extract_cube("time_mean").coord("time").bounds is not None
    assert cubes.extract_cube("all_mean").coord("time").bounds is not None
    assert cubes.extract_cube("multi_mean").coord("time").bounds is not None


def test_check_combine_point_observations_noobs(cube):
    """Ensure _check_combine_point_observations has no effect for non-observation cube."""
    c1 = iris.cube.CubeList([cube])
    c2 = read._check_combine_point_observations(c1)
    assert c2 == iris.cube.CubeList([cube])
    assert c2[0].data.all() == c1[0].data.all()


def test_check_combine_point_observations_single_obs(cube):
    """Ensure _check_combine_point_observations handles single observation source."""
    cube = collapse.collapse(cube, ["grid_longitude"], "MEAN")
    cube.coord("grid_latitude").rename("station")
    cube.coord("station").points = np.arange(len(cube.coord("station").points))
    cube.add_aux_coord(
        iris.coords.AuxCoord(cube.coord("station").points, var_name="obs_source"), 1
    )
    c1 = iris.cube.CubeList([cube])
    c2 = read._check_combine_point_observations(c1)
    assert c2 == iris.cube.CubeList([cube])
    assert all(
        x == y
        for x, y in zip(
            c2[0].coord("station").points,
            np.arange(len(cube.coord("station").points)),
            strict=True,
        )
    )
    assert "obs_source" not in [coord.name() for coord in cube.coords()]


def test_check_combine_point_observations_multiple_obs(cube):
    """Ensure _check_combine_point_observations handles single observation source."""
    cube = collapse.collapse(cube, ["grid_longitude"], "MEAN")
    cube.coord("grid_latitude").rename("station")
    cube.coord("station").points = np.arange(len(cube.coord("station").points))
    cube2 = cube.copy()
    c1 = iris.cube.CubeList([cube, cube2])
    c2 = read._check_combine_point_observations(c1)
    assert c2 == iris.cube.CubeList([cube, cube2])
    assert all(
        x == y
        for x, y in zip(
            c2[0].coord("station").points,
            np.arange(len(cube.coord("station").points)),
            strict=True,
        )
    )
    assert all(
        x != y
        for x, y in zip(
            c2[1].coord("station").points,
            np.arange(len(cube.coord("station").points)),
            strict=True,
        )
    )
    assert all(
        x == y
        for x, y in zip(
            c2[1].coord("station").points,
            np.arange(len(cube.coord("station").points)) + 17,
            strict=True,
        )
    )


def test_compute_winds(vector_cubes, tmp_working_dir):
    """Ensure _compute_winds calculates wind_speed from component inputs."""
    constraint = constraints.generate_var_constraint("wind_speed_at_10m")
    assert len(vector_cubes) == 2
    vector_cubes[0].rename("eastward_wind_at_10m")
    vector_cubes[1].rename("northward_wind_at_10m")
    output_cubes = read._compute_winds(vector_cubes, constraint=constraint)
    assert len(output_cubes) == 1
    assert output_cubes.extract(iris.Constraint("wind_speed_at_10m"))
    assert (
        output_cubes.extract(iris.Constraint("wind_speed_at_10m"))[0].units == "m s-1"
    )
    u = vector_cubes[0].data
    v = vector_cubes[1].data
    expected_wind = (u**2 + v**2) ** 0.5
    assert np.allclose(output_cubes[0].data, expected_wind, rtol=1e-6, atol=1e-2)


def test_compute_winds_nocomponents(cube, tmp_working_dir):
    """Ensure _compute_winds does not impact non-wind inputs."""
    output_cubes = read._compute_winds([cube, cube])
    assert len(output_cubes) == 2
    assert np.allclose(output_cubes[0].data, cube.data, rtol=1e-6, atol=1e-2)


def test_compute_winds_multi_vars(cube, vector_cubes, tmp_working_dir):
    """Ensure _compute_winds extends multiple input variable cubelist."""
    # Add cube of air_temperature to CubeList containing wind components.
    assert len(vector_cubes) == 2
    constraint = constraints.generate_var_constraint(
        [
            "air_temperature",
            "wind_speed_at_10m",
            "eastward_wind_at_10m",
            "northward_wind_at_10m",
        ]
    )
    vector_cubes[0].rename("eastward_wind_at_10m")
    vector_cubes[1].rename("northward_wind_at_10m")

    output_cubes = read._compute_winds(
        iris.cube.CubeList([cube, vector_cubes[0], vector_cubes[1]]),
        constraint=constraint,
    )
    assert len(vector_cubes) == 2
    assert len(output_cubes) == 4
    assert output_cubes.extract(iris.Constraint("eastward_wind_at_10m"))
    assert output_cubes.extract(iris.Constraint("northward_wind_at_10m"))
    assert output_cubes.extract(iris.Constraint("wind_speed_at_10m"))
    # Ensure non-wind cube retained in output following wind_speed calculation.
    assert output_cubes.extract(iris.Constraint("air_temperature"))

    u = vector_cubes[0].data
    v = vector_cubes[1].data
    expected_wind = (u**2 + v**2) ** 0.5
    output_wind = output_cubes.extract(iris.Constraint("wind_speed_at_10m"))[0]
    assert np.allclose(output_wind.data, expected_wind, rtol=1e-6, atol=1e-2)


def test_compute_wind_no_constraint(wind_cubelist_um):
    """No constraint given should return the cubelist unchanged."""
    cubes = read._compute_winds(wind_cubelist_um)
    assert cubes == wind_cubelist_um


def test_wind_um(wind_cubelist_um):
    """UM cubes filtered to wind speed only."""
    cubes = wind_cubelist_um.copy()
    constraint = constraints.generate_var_constraint("wind_speed_at_10m")
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 1
    speed = cubes.extract_cube(iris.Constraint("wind_speed_at_10m"))
    assert speed.standard_name == "wind_speed"


def test_wind_um_eastward(wind_cubelist_um):
    """UM cubes filtered to eastward wind only."""
    cubes = wind_cubelist_um.copy()
    constraint = constraints.generate_var_constraint("eastward_wind_at_10m")
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 1
    eastward = cubes.extract_cube(iris.Constraint("eastward_wind_at_10m"))
    assert eastward.standard_name == "x_wind"


def test_wind_um_northward(wind_cubelist_um):
    """UM cubes filtered to northward wind only."""
    cubes = wind_cubelist_um.copy()
    constraint = constraints.generate_var_constraint("northward_wind_at_10m")
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 1
    northward = cubes.extract_cube(iris.Constraint("northward_wind_at_10m"))
    assert northward.standard_name == "y_wind"


def test_wind_um_northward_and_eastward(wind_cubelist_um):
    """UM cubes filtered to both wind components."""
    cubes = wind_cubelist_um.copy()
    constraint = constraints.generate_var_constraint(
        ["eastward_wind_at_10m", "northward_wind_at_10m"]
    )
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 2
    eastward = cubes.extract_cube(iris.Constraint("eastward_wind_at_10m"))
    northward = cubes.extract_cube(iris.Constraint("northward_wind_at_10m"))
    assert eastward.standard_name == "x_wind"
    assert northward.standard_name == "y_wind"


def test_wind_um_all(wind_cubelist_um):
    """UM cubes filtered to wind speed and both wind components."""
    cubes = wind_cubelist_um.copy()
    constraint = constraints.generate_var_constraint(
        ["wind_speed_at_10m", "eastward_wind_at_10m", "northward_wind_at_10m"]
    )
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 3
    speed = cubes.extract_cube(iris.Constraint("wind_speed_at_10m"))
    eastward = cubes.extract_cube(iris.Constraint("eastward_wind_at_10m"))
    northward = cubes.extract_cube(iris.Constraint("northward_wind_at_10m"))
    assert speed.standard_name == "wind_speed"
    assert eastward.standard_name == "x_wind"
    assert northward.standard_name == "y_wind"


def test_wind_lfric(wind_cubelist_lfric):
    """LFRic cubes filtered to wind speed only."""
    cubes = wind_cubelist_lfric.copy()
    constraint = constraints.generate_var_constraint("wind_speed_at_10m")
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 1
    speed = cubes.extract_cube(iris.Constraint("wind_speed_at_10m"))
    assert speed.var_name == "wspd10m"


def test_wind_lfric_eastward(wind_cubelist_lfric):
    """LFRic cubes filtered to eastward wind only."""
    cubes = wind_cubelist_lfric.copy()
    constraint = constraints.generate_var_constraint("eastward_wind_at_10m")
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 1
    eastward = cubes.extract_cube(iris.Constraint("eastward_wind_at_10m"))
    assert eastward.var_name == "u10m"


def test_wind_lfric_northward(wind_cubelist_lfric):
    """LFRic cubes filtered to northward wind only."""
    cubes = wind_cubelist_lfric.copy()
    constraint = constraints.generate_var_constraint("northward_wind_at_10m")
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 1
    northward = cubes.extract_cube(iris.Constraint("northward_wind_at_10m"))
    assert northward.var_name == "v10m"


def test_wind_lfric_northward_and_eastward(wind_cubelist_lfric):
    """LFRic cubes filtered to both wind components."""
    cubes = wind_cubelist_lfric.copy()
    constraint = constraints.generate_var_constraint(
        ["eastward_wind_at_10m", "northward_wind_at_10m"]
    )
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 2
    eastward = cubes.extract_cube(iris.Constraint("eastward_wind_at_10m"))
    northward = cubes.extract_cube(iris.Constraint("northward_wind_at_10m"))
    assert eastward.var_name == "u10m"
    assert northward.var_name == "v10m"


def test_wind_lfric_all(wind_cubelist_lfric):
    """LFRic cubes filtered to speed and both wind components."""
    cubes = wind_cubelist_lfric.copy()
    constraint = constraints.generate_var_constraint(
        ["wind_speed_at_10m", "eastward_wind_at_10m", "northward_wind_at_10m"]
    )
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 3
    speed = cubes.extract_cube(iris.Constraint("wind_speed_at_10m"))
    eastward = cubes.extract_cube(iris.Constraint("eastward_wind_at_10m"))
    northward = cubes.extract_cube(iris.Constraint("northward_wind_at_10m"))
    assert speed.var_name == "wspd10m"
    assert eastward.var_name == "u10m"
    assert northward.var_name == "v10m"


def test_wind_observed(wind_cubelist_observed):
    """Observed cubes filtered to speed."""
    cubes = wind_cubelist_observed.copy()
    constraint = constraints.generate_var_constraint(
        ["observed_wind_speed_at_10m", "wind_speed_at_10m"]
    )
    cubes = read._compute_winds(cubes, constraint=constraint)
    assert len(cubes) == 1
    observed_speed = cubes.extract_cube(iris.Constraint("observed_wind_speed_at_10m"))
    assert observed_speed


def test_wind_combined_constraint(wind_cubelist_um):
    """UM cubes filtered to wind speed only."""
    cubes = wind_cubelist_um.copy()
    var_constraint = constraints.generate_var_constraint("wind_speed_at_10m")
    constraint_1 = iris.Constraint(name="air_potential_temperature")
    constraint_2 = iris.Constraint(name="temperature_at_screen_level")
    combined_constraint_1 = var_constraint & constraint_1
    combined_constraint_2 = combined_constraint_1 & constraint_2
    cubes = read._compute_winds(cubes, constraint=combined_constraint_2)
    assert len(cubes) == 1
    speed = cubes.extract_cube(iris.Constraint("wind_speed_at_10m"))
    assert speed.standard_name == "wind_speed"


def test_flatten_single_constraint():
    """A single constraint is returned unchanged."""
    constraint = iris.Constraint(name="wind_speed_at_10m")
    flattened = list(read._flatten_combined_constraint(constraint))
    assert flattened == [constraint]


def test_probe_variables(tmp_path):
    """Test probing variables from a file."""
    cube1 = iris.cube.Cube(
        np.ones((2, 2)),
        long_name="temperature_at_screen_level",
    )
    cube2 = iris.cube.Cube(
        np.ones((2, 2)),
        long_name="eastward_wind_at_10m",
    )

    input_file = tmp_path / "test.nc"
    iris.save([cube1, cube2], input_file)

    result = read._probe_variables(str(input_file))

    assert result == [
        "eastward_wind_at_10m",
        "temperature_at_screen_level",
    ]


def test_probe_variables_10mwind_added(tmp_path):
    """Test 10m wind added if suitable."""
    cube1 = iris.cube.Cube(
        np.ones((2, 2)),
        long_name="eastward_wind_at_10m",
    )
    cube2 = iris.cube.Cube(
        np.ones((2, 2)),
        long_name="northward_wind_at_10m",
    )

    input_file = tmp_path / "test.nc"
    iris.save([cube1, cube2], input_file)

    result = read._probe_variables(str(input_file))

    assert result == [
        "eastward_wind_at_10m",
        "northward_wind_at_10m",
        "wind_speed_at_10m",
    ]


def test_probe_variables_ignores_missing_long_names(tmp_path):
    """Test cubes without long names are not returned."""
    cube1 = iris.cube.Cube(
        np.ones((2, 2)),
        long_name="temperature_at_screen_level",
    )
    cube2 = iris.cube.Cube(
        np.ones((2, 2)),
        standard_name="air_temperature",
    )

    input_file = tmp_path / "test.nc"
    iris.save([cube1, cube2], input_file)

    result = read._probe_variables(str(input_file))

    assert result == ["temperature_at_screen_level"]


def test_probe_variables_no_long_names(tmp_path):
    """Test probing cubes with no long names returns an empty list."""
    cube = iris.cube.Cube(
        np.ones((2, 2)),
        standard_name="air_temperature",
    )

    input_file = tmp_path / "test.nc"
    iris.save(cube, input_file)

    assert read._probe_variables(str(input_file)) == []


def test_extract_projected_latlon_cuts_out_subarea(mercator_cube):
    """A box inside the domain returns a smaller cube on the same grid."""
    result = read._extract_projected_latlon(
        mercator_cube, lats=(51.0, 52.0), lons=(-3.0, -1.0)
    )

    assert result.shape[0] < mercator_cube.shape[0]
    assert result.shape[1] < mercator_cube.shape[1]
    assert result.coord("projection_x_coordinate").coord_system == (
        mercator_cube.coord("projection_x_coordinate").coord_system
    )


def test_extract_projected_latlon_outside_domain_raises(mercator_cube):
    """A box with no grid points in it raises a ValueError."""
    with pytest.raises(ValueError, match="Region cutout error"):
        read._extract_projected_latlon(
            mercator_cube, lats=(10.0, 11.0), lons=(100.0, 101.0)
        )
