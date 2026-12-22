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

"""Fixtures defined in this module will be available to all tests.

https://docs.pytest.org/en/latest/reference/fixtures.html#conftest-py-sharing-fixtures-across-multiple-files
"""

import datetime
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

import cf_units
import cftime
import iris
import iris.coord_systems
import iris.coords
import iris.cube
import numpy as np
import pytest
from iris.coords import AuxCoord, DimCoord
from iris.cube import Cube, CubeList

from CSET.operators import collapse, constraints, filters, read, regrid


# Special function that is run after all the tests finish.
def pytest_sessionfinish(session, exitstatus):
    """Check we didn't leak any plotting files during testing."""
    assert not (Path.cwd() / "meta.json").exists(), (
        "meta.json in top level directory. This usually indicates a test "
        "is not using the `tmp_working_dir` fixture when it should."
    )


@pytest.fixture
def cdl_to_nc_path(tmp_path) -> Callable[[str], Path]:
    """Get a callback that will create a temporary NetCDF file based on a CDL definition."""

    def cdl_to_nc(cdl: str) -> Path:
        """
        Convert a CDL description into a netcdf file.

        Parameters
        ----------
        name
            prefix of the output file name
        cdl
            CDL description of the data
        output
            output directory

        Returns
        -------
            Path of the created netcdf file (``{outdir}/{name}.nc``)

        Notes
        -----
        See https://docs.unidata.ucar.edu/nug/2.0-draft/cdl.html for the details of
        CDL format.
        """
        # Random UUID
        name = uuid4()

        cdl_path = tmp_path / f"{name}.cdl"
        nc_path = tmp_path / f"{name}.nc"
        with open(cdl_path, "w") as f:
            f.write(cdl)
        subprocess.run(
            ["ncgen", "-k", "nc4", "-o", str(nc_path), str(cdl_path)], check=True
        )
        return nc_path

    return cdl_to_nc


@pytest.fixture
def cdl_to_cubes(
    cdl_to_nc_path,
) -> Callable[[str, str | iris.Constraint | None], iris.cube.CubeList]:
    """Get a callback that will create CSET cubes based on a CDL definition."""

    def callback(
        cdl: str, constraint: str | iris.Constraint | None = None
    ) -> iris.cube.CubeList:
        path = cdl_to_nc_path(cdl)
        return read.read_cubes(path, constraint)

    return callback


@pytest.fixture
def cdl_to_cube(
    cdl_to_nc_path,
) -> Callable[[str, str | iris.Constraint | None], iris.cube.Cube]:
    """Get a callback that will create a CSET cube based on a CDL definition."""

    def callback(
        cdl: str, constraint: str | iris.Constraint | None = None
    ) -> iris.cube.Cube:
        path = cdl_to_nc_path(cdl)
        return read.read_cube(path, constraint)

    return callback


@pytest.fixture()
def tmp_working_dir(tmp_path, monkeypatch) -> Path:
    """Change the working directory for a test."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture()
def workflow(tmp_path) -> Path:
    """Extract a fresh workflow."""
    subprocess.run(["cset", "extract-workflow", str(tmp_path)], check=True)
    workflow_dir: Path = next(tmp_path.glob("cset-workflow-v*"))
    # Copy example configuration into place.
    shutil.copyfile(
        workflow_dir / "rose-suite.conf.example", workflow_dir / "rose-suite.conf"
    )
    return workflow_dir


# Session scope fixtures, so the test data only has to be loaded from disk
# once, then make an in-memory copy whenever it is reused.
@pytest.fixture(scope="session")
def cubes_readonly():
    """Get an iris CubeList. NOT safe to modify."""
    return read.read_cubes("tests/test_data/air_temp.nc")


@pytest.fixture()
def cubes(cubes_readonly):
    """Get an iris CubeList. Safe to modify."""
    return cubes_readonly.copy()


@pytest.fixture(scope="session")
def cube_readonly(cubes_readonly):
    """Get an iris Cube. NOT safe to modify."""
    return filters.filter_cubes(
        cubes_readonly, constraints.generate_cell_methods_constraint([])
    )


@pytest.fixture()
def cube(cube_readonly):
    """Get an iris Cube. Safe to modify."""
    return cube_readonly.copy()


@pytest.fixture()
def model_obs_cubes(cubes_readonly):
    """Get an iris Cube. Safe to modify."""
    return cubes_readonly.copy()


@pytest.fixture(scope="session")
def slammed_lfric_cube_readonly():
    """Get an iris Cube of slammed LFRic data. NOT safe to modify."""
    return read.read_cube("tests/test_data/slammed_lfric_air_temp.nc")


@pytest.fixture()
def slammed_lfric_cube(slammed_lfric_cube_readonly):
    """Get an iris Cube of slammed LFRic data. Safe to modify."""
    return slammed_lfric_cube_readonly.copy()


@pytest.fixture(scope="session")
def vertical_profile_cube_readonly():
    """Get a vertical profile Cube. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/air_temperature_vertical_profile_as_series.nc"
    )


@pytest.fixture()
def vertical_profile_cube(vertical_profile_cube_readonly):
    """Get a vertical profile Cube. It is safe to modify."""
    return vertical_profile_cube_readonly.copy()


@pytest.fixture(scope="session")
def vector_cubes_readonly():
    """Get vector plot cubes. It is NOT safe to modify."""
    # Read the input cubes.
    in_cubes = read.read_cubes("tests/test_data/u10_v10.nc")
    # Generate constraints for the u and v components of the wind.
    var_constraint_u = constraints.generate_var_constraint("eastward_wind")
    var_constraint_v = constraints.generate_var_constraint("northward_wind")
    lev_contraint = constraints.generate_level_constraint("height", 10)
    combined_constraint_u = constraints.combine_constraints(
        a=var_constraint_u, b=lev_contraint
    )
    combined_constraint_v = constraints.combine_constraints(
        a=var_constraint_v, b=lev_contraint
    )
    # filter the cubes using the constraints.
    cube_u = filters.filter_cubes(in_cubes, combined_constraint_u)
    cube_v = filters.filter_cubes(in_cubes, combined_constraint_v)
    return iris.cube.CubeList([cube_u, cube_v])


@pytest.fixture()
def vector_cubes(vector_cubes_readonly):
    """Get vector plot cubes."""
    return vector_cubes_readonly.copy()


@pytest.fixture(scope="session")
def histogram_cube_readonly():
    """Get a histogram Cube. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/air_temperature_vertical_profile_as_series.nc"
    )


@pytest.fixture()
def histogram_cube(histogram_cube_readonly):
    """Get a histogram Cube."""
    return histogram_cube_readonly.copy()


@pytest.fixture(scope="session")
def field2d_cube_readonly():
    """Get a 2D Cube for testing power spectrum code. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/air_temperature_lat_lon.nc")


@pytest.fixture()
def field2d_cube(field2d_cube_readonly):
    """Get a 2D cube for testing power spectrum code."""
    return field2d_cube_readonly.copy()


@pytest.fixture(scope="session")
def power_spectrum_cube_readonly():
    """Get a Cube for testing power spectrum code. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/power_spectrum_temperature_at_pressure_levels_pressure_250_1time.nc"
    )


@pytest.fixture()
def power_spectrum_cube(power_spectrum_cube_readonly):
    """Get a Cube for testing power spectrum code."""
    return power_spectrum_cube_readonly.copy()


@pytest.fixture(scope="session")
def regrid_rectilinear_cube_readonly():
    """Get a cube to test with. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/regrid/regrid_rectilinearGeogCS.nc", "surface_altitude"
    )


@pytest.fixture()
def regrid_rectilinear_cube(regrid_rectilinear_cube_readonly):
    """Get a cube to test with. It is safe to modify."""
    return regrid_rectilinear_cube_readonly.copy()


@pytest.fixture(scope="session")
def transect_source_cube_readonly():
    """Get a 3D cube to test with. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/transect_test_umpl.nc")


@pytest.fixture()
def transect_source_cube(transect_source_cube_readonly):
    """Get a 3D cube to test with. It is safe to modify."""
    return transect_source_cube_readonly.copy()


@pytest.fixture(scope="session")
def cardington_cube_readonly():
    """Get a 3D cube to test with. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/cardington_air_temp_test.nc")


@pytest.fixture()
def cardington_cube(cardington_cube_readonly):
    """Get a 3D cube to test with. It is safe to modify."""
    return cardington_cube_readonly.copy()


@pytest.fixture(scope="session")
def long_forecast_read_only():
    """Get long_forecast to run tests on. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/long_forecast_air_temp_fcst_1.nc", "air_temperature"
    )


@pytest.fixture()
def long_forecast(long_forecast_read_only):
    """Get long_forecast to run tests on. It is safe to modify."""
    return long_forecast_read_only.copy()


@pytest.fixture(scope="session")
def long_forecast_multi_day_read_only():
    """Get long_forecast_multi_day to run tests on. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/long_forecast_air_temp_multi_day.nc", "air_temperature"
    )


@pytest.fixture()
def long_forecast_multi_day(long_forecast_multi_day_read_only):
    """Get long_forecast_multi_day to run tests on. It is safe to modify."""
    return long_forecast_multi_day_read_only.copy()


@pytest.fixture(scope="session")
def long_forecast_many_cubes_read_only():
    """Get long_forecast_may_cubes to run tests on. It is NOT safe to modify."""
    return read.read_cubes(
        "tests/test_data/long_forecast_air_temp_fcst_*.nc", "air_temperature"
    )


@pytest.fixture()
def long_forecast_many_cubes(long_forecast_many_cubes_read_only):
    """Get long_forecast_may_cubes to run tests on. It is safe to modify."""
    return long_forecast_many_cubes_read_only.copy()


@pytest.fixture(scope="session")
def model_level_cube_read_only():
    """Get model level cube to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/model_level_test.nc")


@pytest.fixture()
def model_level_cube(model_level_cube_read_only):
    """Get model level cube to run tests on. It is safe to modify."""
    return model_level_cube_read_only.copy()


@pytest.fixture(scope="session")
def global_cube_read_only():
    """Get global cube to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/air_temperature_global.nc")


@pytest.fixture()
def global_cube(global_cube_read_only):
    """Get global cube to run tests on. It is safe to modify."""
    return global_cube_read_only.copy()


@pytest.fixture(scope="session")
def ensemble_cube_read_only():
    """Get ensemble cube to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/exeter_em*.nc")


@pytest.fixture()
def ensemble_cube(ensemble_cube_read_only):
    """Get ensemble cube to run tests on. It is safe to modify."""
    return ensemble_cube_read_only.copy()


@pytest.fixture(scope="session")
def visibility_cube_read_only():
    """Get visibility cube to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/aviation/vis_avi.nc")


@pytest.fixture()
def visibility_cube(visibility_cube_read_only):
    """Get visibility cube to run tests on. It is safe to modify."""
    return visibility_cube_read_only.copy()


@pytest.fixture(scope="session")
def cloud_base_cube_read_only():
    """Get cloud base altitude cube to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/aviation/cld_base_avi.nc")


@pytest.fixture()
def cloud_base_cube(cloud_base_cube_read_only):
    """Get cloud base altitude cube to run tests on. It is safe to modify."""
    return cloud_base_cube_read_only.copy()


@pytest.fixture(scope="session")
def orography_cube_read_only():
    """Get orography cube to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/aviation/Orography_2D_avi.nc")


@pytest.fixture()
def orography_cube(orography_cube_read_only):
    """Get orography cube to run tets on. It is safe to modify."""
    return orography_cube_read_only.copy()


@pytest.fixture(scope="session")
def orography_3D_cube_read_only():
    """Get 3D orography cube to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/aviation/Orography_3D_avi.nc")


@pytest.fixture()
def orography_3D_cube(orography_3D_cube_read_only):
    """Get 3D orography cube to run tests on. It is safe to modify."""
    return orography_3D_cube_read_only.copy()


@pytest.fixture(scope="session")
def orography_4D_cube_read_only():
    """Get 4D orography cube to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/aviation/Orography_4D_avi.nc")


@pytest.fixture()
def orography_4D_cube(orography_4D_cube_read_only):
    """Get 4D orography cube to run tests on. It is safe to modify."""
    return orography_4D_cube_read_only.copy()


@pytest.fixture()
def temperature_for_conversions_cube_read_only():
    """Get temperature cube for conversions to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/pressure/air_temperature.nc")


@pytest.fixture()
def temperature_for_conversions_cube(temperature_for_conversions_cube_read_only):
    """Get temperature cube for conversions to run tests on. It is safe to modify."""
    return temperature_for_conversions_cube_read_only.copy()


@pytest.fixture()
def pressure_for_conversions_cube_read_only():
    """Get pressure cube for conversions to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/pressure/pressure.nc")


@pytest.fixture()
def pressure_for_conversions_cube(pressure_for_conversions_cube_read_only):
    """Get pressure cube for conversions to run tests on. It is safe to modify."""
    return pressure_for_conversions_cube_read_only.copy()


@pytest.fixture()
def relative_humidity_for_conversions_cube_read_only():
    """Get relative humidity cube for conversions to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/pressure/relative_humidity.nc")


@pytest.fixture()
def relative_humidity_for_conversions_cube(
    relative_humidity_for_conversions_cube_read_only,
):
    """Get relative humidity cube for conversions to run tests on. It is safe to modify."""
    return relative_humidity_for_conversions_cube_read_only.copy()


@pytest.fixture()
def specific_humidity_for_conversions_cube_read_only():
    """Get specific humidity cube for conversions to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/specific_humidity.nc")


@pytest.fixture()
def specific_humidity_for_conversions_cube(
    specific_humidity_for_conversions_cube_read_only,
):
    """Get specific humidity cube for conversions to run tests on. It is safe to modify."""
    return specific_humidity_for_conversions_cube_read_only.copy()


@pytest.fixture()
def mixing_ratio_for_conversions_cube_read_only():
    """Get mixing ratio cube for conversions to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/mixing_ratio.nc")


@pytest.fixture()
def mixing_ratio_for_conversions_cube(
    mixing_ratio_for_conversions_cube_read_only,
):
    """Get mixing ratio cube for conversions to run tests on. It is safe to modify."""
    return mixing_ratio_for_conversions_cube_read_only.copy()


@pytest.fixture()
def maul_mask_read_only():
    """Get maul mask cube for precipitation tests. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/basic_maul_mask.nc")


@pytest.fixture()
def maul_mask(maul_mask_read_only):
    """Get maul mask cube for precipitation tests. It is safe to modify."""
    return maul_mask_read_only.copy()


@pytest.fixture()
def maul_mask_member_read_only():
    """Get maul mask cube for precipitation tests. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/basic_maul_mask_member.nc")


@pytest.fixture()
def maul_mask_member(maul_mask_member_read_only):
    """Get maul mask cube for precipitation tests. It is safe to modify."""
    return maul_mask_member_read_only.copy()


@pytest.fixture()
def maul_mask_time_read_only():
    """Get maul mask cube for precipitation tests. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/basic_maul_mask_time.nc")


@pytest.fixture()
def maul_mask_time(maul_mask_time_read_only):
    """Get maul mask cube for precipitation tests. It is safe to modify."""
    return maul_mask_time_read_only.copy()


@pytest.fixture()
def maul_mask_all_read_only():
    """Get maul mask cube for precipitation tests. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/basic_maul_mask_all.nc")


@pytest.fixture()
def maul_mask_all(maul_mask_all_read_only):
    """Get maul mask cube for precipitation tests. It is safe to modify."""
    return maul_mask_all_read_only.copy()


@pytest.fixture()
def precalc_maul_number_3d_read_only():
    """Get precalculated number of mauls for precipitation tests. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/precalc_number_3d.nc")


@pytest.fixture()
def precalc_maul_number_3d(precalc_maul_number_3d_read_only):
    """Get precalculated number of mauls for precipitation tests. It is safe to modify."""
    return precalc_maul_number_3d_read_only.copy()


@pytest.fixture()
def precalc_maul_base_3d_read_only():
    """Get precalculated base of mauls for precipitation tests. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/precalc_base_3d.nc")


@pytest.fixture()
def precalc_maul_base_3d(precalc_maul_base_3d_read_only):
    """Get precalculated base of mauls for precipitation tests. It is safe to modify."""
    return precalc_maul_base_3d_read_only.copy()


@pytest.fixture()
def precalc_maul_depth_3d_read_only():
    """Get precalculated depth of mauls for precipitation tests. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/precalc_depth_3d.nc")


@pytest.fixture()
def precalc_maul_depth_3d(precalc_maul_depth_3d_read_only):
    """Get precalculated depth of mauls for precipitation tests. It is safe to modify."""
    return precalc_maul_depth_3d_read_only.copy()


@pytest.fixture()
def precalc_maul_number_4d_time_read_only():
    """Get precalculated number for time change dimension. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/maul_time_4d_number.nc")


@pytest.fixture()
def precalc_maul_number_4d_time(precalc_maul_number_4d_time_read_only):
    """Get precalculated number for time change dimension. It is safe to modify."""
    return precalc_maul_number_4d_time_read_only.copy()


@pytest.fixture()
def precalc_maul_base_4d_time_read_only():
    """Get precalculated base for time change dimension. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/maul_time_4d_base.nc")


@pytest.fixture()
def precalc_maul_base_4d_time(precalc_maul_base_4d_time_read_only):
    """Get precalculated base for time change dimension. It is safe to modify."""
    return precalc_maul_base_4d_time_read_only.copy()


@pytest.fixture()
def precalc_maul_depth_4d_time_read_only():
    """Get precalculated depth for time change dimension. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/maul_time_4d_depth.nc")


@pytest.fixture()
def precalc_maul_depth_4d_time(precalc_maul_depth_4d_time_read_only):
    """Get precalculated depth for time change dimension. It is safe to modify."""
    return precalc_maul_depth_4d_time_read_only.copy()


@pytest.fixture()
def precalc_maul_number_4d_realization_read_only():
    """Get precalculated number for realization change dimension. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/maul_member_4d_number.nc")


@pytest.fixture()
def precalc_maul_number_4d_realization(precalc_maul_number_4d_realization_read_only):
    """Get precalculated number for realization change dimension. It is safe to modify."""
    return precalc_maul_number_4d_realization_read_only.copy()


@pytest.fixture()
def precalc_maul_base_4d_realization_read_only():
    """Get precalculated base for realization change dimension. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/maul_member_4d_base.nc")


@pytest.fixture()
def precalc_maul_base_4d_realization(precalc_maul_base_4d_realization_read_only):
    """Get precalculated base for realization change dimension. It is safe to modify."""
    return precalc_maul_base_4d_realization_read_only.copy()


@pytest.fixture()
def precalc_maul_depth_4d_realization_read_only():
    """Get precalculated depth for realization change dimension. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/maul_member_4d_depth.nc")


@pytest.fixture()
def precalc_maul_depth_4d_realization(precalc_maul_depth_4d_realization_read_only):
    """Get precalculated depth for realization change dimension. It is safe to modify."""
    return precalc_maul_depth_4d_realization_read_only.copy()


@pytest.fixture()
def precalc_maul_number_5d_read_only():
    """Get precalculated number for 5D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/maul_member_5d_number.nc")


@pytest.fixture()
def precalc_maul_number_5d(precalc_maul_number_5d_read_only):
    """Get precalculated number for 5D data. It is safe to modify."""
    return precalc_maul_number_5d_read_only.copy()


@pytest.fixture()
def precalc_maul_base_5d_read_only():
    """Get precalculated base for 5D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/maul_member_5d_base.nc")


@pytest.fixture()
def precalc_maul_base_5d(precalc_maul_base_5d_read_only):
    """Get precalculated base for 5D data. It is safe to modify."""
    return precalc_maul_base_5d_read_only.copy()


@pytest.fixture()
def precalc_maul_depth_5d_read_only():
    """Get precalculated depth for 5D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/maul_member_5d_depth.nc")


@pytest.fixture()
def precalc_maul_depth_5d(precalc_maul_depth_5d_read_only):
    """Get precalculated depth for 5D data. It is safe to modify."""
    return precalc_maul_depth_5d_read_only.copy()


@pytest.fixture()
def mr_3d_read_only():
    """Get mixing ratio 3D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/mr_basic.nc")


@pytest.fixture()
def mr_3d(mr_3d_read_only):
    """Get mixing ratio 3D data. It is safe to modify."""
    return mr_3d_read_only.copy()


@pytest.fixture()
def mr_time_read_only():
    """Get mixing ratio 4D data varying in time. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/mr_time.nc")


@pytest.fixture()
def mr_time(mr_time_read_only):
    """Get mixing ratio 4D data varying in time. It is safe to modify."""
    return mr_time_read_only.copy()


@pytest.fixture()
def mr_member_read_only():
    """Get mixing ratio 4D data varying in member. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/mr_member.nc")


@pytest.fixture()
def mr_member(mr_member_read_only):
    """Get mixing ratio 4D data varying in member. It is safe to modify."""
    return mr_member_read_only.copy()


@pytest.fixture()
def mr_5d_read_only():
    """Get mixing ratio 5D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/mr_all.nc")


@pytest.fixture()
def mr_5d(mr_5d_read_only):
    """Get mixing ratio 5D data. It is safe to modify."""
    return mr_5d_read_only.copy()


@pytest.fixture()
def rh_3d_read_only():
    """Get relative humidity 3D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/rh_basic.nc")


@pytest.fixture()
def rh_3d(rh_3d_read_only):
    """Get relative humidity 3D data. It is safe to modify."""
    return rh_3d_read_only.copy()


@pytest.fixture()
def rh_time_read_only():
    """Get relative humidity 4D data varying in time. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/rh_time.nc")


@pytest.fixture()
def rh_time(rh_time_read_only):
    """Get relative humidity 4D data varying in time. It is safe to modify."""
    return rh_time_read_only.copy()


@pytest.fixture()
def rh_member_read_only():
    """Get relative humidity 4D data varying in member. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/rh_member.nc")


@pytest.fixture()
def rh_member(rh_member_read_only):
    """Get relative humidity 4D data varying in member. It is safe to modify."""
    return rh_member_read_only.copy()


@pytest.fixture()
def rh_5d_read_only():
    """Get relative humidity 5D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/rh_all.nc")


@pytest.fixture()
def rh_5d(rh_5d_read_only):
    """Get relative humidity 5D data. It is safe to modify."""
    return rh_5d_read_only.copy()


@pytest.fixture()
def pw_3d_read_only():
    """Get precipitable water 3D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/pw_basic.nc")


@pytest.fixture()
def pw_3d(pw_3d_read_only):
    """Get precipitable water 3D data. It is safe to modify."""
    return pw_3d_read_only.copy()


@pytest.fixture()
def pw_time_read_only():
    """Get precipitable water 4D data varying in time. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/pw_time.nc")


@pytest.fixture()
def pw_time(pw_time_read_only):
    """Get precipitable water 4D data varying in time. It is safe to modify."""
    return pw_time_read_only.copy()


@pytest.fixture()
def pw_member_read_only():
    """Get precipitable water 4D data varying in member. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/pw_member.nc")


@pytest.fixture()
def pw_member(pw_member_read_only):
    """Get precipitable water 4D data varying in member. It is safe to modify."""
    return pw_member_read_only.copy()


@pytest.fixture()
def pw_5d_read_only():
    """Get precipitable water 5D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/pw_all.nc")


@pytest.fixture()
def pw_5d(pw_5d_read_only):
    """Get precipitable water 5D data. It is safe to modify."""
    return pw_5d_read_only.copy()


@pytest.fixture()
def spw_3d_read_only():
    """Get saturation precipitable water 3D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/spw_basic.nc")


@pytest.fixture()
def spw_3d(spw_3d_read_only):
    """Get saturation precipitable water 3D data. It is safe to modify."""
    return spw_3d_read_only.copy()


@pytest.fixture()
def spw_time_read_only():
    """Get saturation precipitable water 4D data varying in time. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/spw_time.nc")


@pytest.fixture()
def spw_time(spw_time_read_only):
    """Get saturation precipitable water 4D data varying in time. It is safe to modify."""
    return spw_time_read_only.copy()


@pytest.fixture()
def spw_member_read_only():
    """Get saturation precipitable water 4D data varying in member. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/spw_member.nc")


@pytest.fixture()
def spw_member(spw_member_read_only):
    """Get saturation precipitable water 4D data varying in member. It is safe to modify."""
    return spw_member_read_only.copy()


@pytest.fixture()
def spw_5d_read_only():
    """Get saturation precipitable water 5D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/spw_all.nc")


@pytest.fixture()
def spw_5d(spw_5d_read_only):
    """Get saturation precipitable water 5D data. It is safe to modify."""
    return spw_5d_read_only.copy()


@pytest.fixture()
def sf_3d_read_only():
    """Get saturation fraction 3D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/humidity/sf_basic.nc")


@pytest.fixture()
def sf_3d(sf_3d_read_only):
    """Get saturation fraction 3D data. It is safe to modify."""
    return sf_3d_read_only.copy()


@pytest.fixture()
def u_wind_maul_all_read_only():
    """Get u wind for 5D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/u_wind_all.nc")


@pytest.fixture()
def u_wind_maul_all(u_wind_maul_all_read_only):
    """Get u wind for 5D data. It is safe to modify."""
    return u_wind_maul_all_read_only.copy()


@pytest.fixture()
def u_wind_maul_time_read_only():
    """Get u wind for 4D data varying in time. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/u_wind_time.nc")


@pytest.fixture()
def u_wind_maul_time(u_wind_maul_time_read_only):
    """Get v wind for 4D data varying in time. It is safe to modify."""
    return u_wind_maul_time_read_only.copy()


@pytest.fixture()
def u_wind_maul_member_read_only():
    """Get u wind for 4D data varying in realization. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/u_wind_member.nc")


@pytest.fixture()
def u_wind_maul_member(u_wind_maul_member_read_only):
    """Get u wind for 4D data varying in realization. It is safe to modify."""
    return u_wind_maul_member_read_only.copy()


@pytest.fixture()
def u_wind_maul_read_only():
    """Get u wind for 3D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/u_wind_basic.nc")


@pytest.fixture()
def u_wind_maul(u_wind_maul_read_only):
    """Get u wind for 3D data. It is safe to modify."""
    return u_wind_maul_read_only.copy()


@pytest.fixture()
def v_wind_maul_all_read_only():
    """Get v wind for 5D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/v_wind_all.nc")


@pytest.fixture()
def v_wind_maul_all(v_wind_maul_all_read_only):
    """Get pv wind for 5D data. It is safe to modify."""
    return v_wind_maul_all_read_only.copy()


@pytest.fixture()
def v_wind_maul_time_read_only():
    """Get v wind for 4D data varying in time. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/u_wind_time.nc")


@pytest.fixture()
def v_wind_maul_time(v_wind_maul_time_read_only):
    """Get v wind for 4D data varying in time. It is safe to modify."""
    return v_wind_maul_time_read_only.copy()


@pytest.fixture()
def v_wind_maul_member_read_only():
    """Get u wind for 4D data varying in realization. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/v_wind_member.nc")


@pytest.fixture()
def v_wind_maul_member(v_wind_maul_member_read_only):
    """Get v wind for 4D data varying in realization. It is safe to modify."""
    return v_wind_maul_member_read_only.copy()


@pytest.fixture()
def v_wind_maul_read_only():
    """Get u wind for 3D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/v_wind_basic.nc")


@pytest.fixture()
def v_wind_maul(v_wind_maul_read_only):
    """Get v wind for 3D data. It is safe to modify."""
    return v_wind_maul_read_only.copy()


@pytest.fixture()
def precalc_wind_below_maul_read_only():
    """Get precalculated wind below maul 3D data. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/precipitation/precalculated_wind_below_maul_3d.nc"
    )


@pytest.fixture()
def precalc_wind_below_maul(precalc_wind_below_maul_read_only):
    """Get precalculated wind below maul for 3D data. It is safe to modify."""
    return precalc_wind_below_maul_read_only.copy()


@pytest.fixture()
def precalc_wind_below_maul_4d_time_read_only():
    """Get precalculated wind below maul 4D data varying time. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/precipitation/precalculated_wind_below_maul_4d_time.nc"
    )


@pytest.fixture()
def precalc_wind_below_maul_4d_time(precalc_wind_below_maul_4d_time_read_only):
    """Get precalculated wind below maul for 4D data varying time. It is safe to modify."""
    return precalc_wind_below_maul_4d_time_read_only.copy()


@pytest.fixture()
def precalc_wind_below_maul_4d_realization_read_only():
    """Get precalculated wind below maul 4D data varying realization. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/precipitation/precalculated_wind_below_maul_4d_realization.nc"
    )


@pytest.fixture()
def precalc_wind_below_maul_4d_realization(
    precalc_wind_below_maul_4d_realization_read_only,
):
    """Get precalculated wind below maul for 4D data varying realization. It is safe to modify."""
    return precalc_wind_below_maul_4d_realization_read_only.copy()


@pytest.fixture()
def precalc_wind_below_maul_5d_read_only():
    """Get precalculated wind below maul 5D data. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/precipitation/precalculated_wind_below_maul_5d.nc"
    )


@pytest.fixture()
def precalc_wind_below_maul_5d(precalc_wind_below_maul_5d_read_only):
    """Get precalculated wind below maul for 5D data. It is safe to modify."""
    return precalc_wind_below_maul_5d_read_only.copy()


@pytest.fixture
def feature_cube() -> iris.cube.Cube:
    """Set up three timesteps and three realizations of data and place into cube."""
    data_arr = np.zeros((3, 3, 10, 10))
    data_arr[0:2, 0, 2:6, 2:6] = 1
    data_arr[0:2, 1, 3:7, 3:7] = 1
    data_arr[0:2, 2, 4:8, 4:8] = 1

    realization = iris.coords.DimCoord(points=[0, 1, 2], standard_name="realization")
    time_units = cf_units.Unit("days since 2000-01-01 00:00:00", calendar="gregorian")
    time_start = datetime.datetime(2010, 1, 1, 0, 0, 0, tzinfo=datetime.UTC)
    time_dt_points = [
        time_start + datetime.timedelta(minutes=5 * idx) for idx in range(3)
    ]
    time_points = [time_units.date2num(time_point) for time_point in time_dt_points]
    time_coord = iris.coords.DimCoord(
        points=time_points, standard_name="time", units=time_units
    )

    coord_system = iris.coord_systems.TransverseMercator(
        latitude_of_projection_origin=55, longitude_of_central_meridian=0
    )
    coord_range = np.arange(0, 100, 10)
    proj_y_coord = iris.coords.DimCoord(
        points=coord_range,
        standard_name="projection_y_coordinate",
        var_name="projection_y_coordinate",
        units="m",
        coord_system=coord_system,
    )
    proj_x_coord = iris.coords.DimCoord(
        points=coord_range,
        standard_name="projection_x_coordinate",
        var_name="projection_x_coordinate",
        units="m",
        coord_system=coord_system,
    )

    proj_y_coord.guess_bounds()
    proj_x_coord.guess_bounds()

    coords = (realization, time_coord, proj_y_coord, proj_x_coord)
    dim_coords_and_dims = [(coord, dim) for dim, coord in enumerate(coords)]
    cube = iris.cube.Cube(
        data=data_arr,
        dim_coords_and_dims=dim_coords_and_dims,
        long_name="crps test",
    )
    return cube


@pytest.fixture()
def north_polar_cube() -> iris.cube.Cube:
    """Set up dummy cube with coords spanning regional north polar coords."""
    cube = iris.cube.Cube(
        np.random.rand(5, 36), standard_name="air_temperature", units="K"
    )
    cube.add_dim_coord(
        iris.coords.DimCoord(
            np.arange(50, 100, 10), standard_name="latitude", units="degrees"
        ),
        0,
    )
    cube.add_dim_coord(
        iris.coords.DimCoord(
            np.arange(0, 360, 10), standard_name="longitude", units="degrees"
        ),
        1,
    )
    return cube


@pytest.fixture()
def south_polar_cube() -> iris.cube.Cube:
    """Set up dummy cube with coords spanning regional south polar coords."""
    cube = iris.cube.Cube(
        np.random.rand(4, 36), standard_name="air_temperature", units="K"
    )
    cube.add_dim_coord(
        iris.coords.DimCoord(
            np.arange(-90, -50, 10), standard_name="latitude", units="degrees"
        ),
        0,
    )
    cube.add_dim_coord(
        iris.coords.DimCoord(
            np.arange(-180, 180, 10), standard_name="longitude", units="degrees"
        ),
        1,
    )
    return cube


@pytest.fixture()
def point_cube(cube) -> iris.cube.Cube:
    """Set up example point_cube."""
    sample_cube = collapse.collapse(cube, ["grid_latitude"], "MEAN")
    sample_cube.remove_coord("grid_latitude")
    sample_cube.coord("grid_longitude").rename("station")
    sample_cube.add_aux_coord(
        iris.coords.AuxCoord(
            np.arange(len(sample_cube.coord("station").points)).astype(str),
            var_name="Station_Name",
        ),
        1,
    )
    sample_cube.add_aux_coord(
        iris.coords.AuxCoord(
            cube.coord("grid_latitude").points[0:13], var_name="grid_latitude"
        ),
        1,
    )
    sample_cube.add_aux_coord(
        iris.coords.AuxCoord(
            cube.coord("grid_longitude").points[0:13], var_name="grid_longitude"
        ),
        1,
    )
    point_cube = regrid.interpolate_to_point_cube(cube, sample_cube)

    return point_cube


@pytest.fixture()
def precalc_direction_shear_read_only():
    """Get precalculated directional shear across maul for 3D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/precalc_dir_shear.nc")


@pytest.fixture()
def precalc_direction_shear(precalc_direction_shear_read_only):
    """Get precalculated directional shear across maul for 3D data. It is safe to modify."""
    return precalc_direction_shear_read_only.copy()


@pytest.fixture()
def precalc_direction_shear_4d_time_read_only():
    """Get precalculated directional shear across maul for 4D data varying time. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/precalc_dir_shear_time.nc")


@pytest.fixture()
def precalc_direction_shear_4d_time(precalc_direction_shear_4d_time_read_only):
    """Get precalculated directional shear across maul for 4D data varying time. It is safe to modify."""
    return precalc_direction_shear_4d_time_read_only.copy()


@pytest.fixture()
def precalc_direction_shear_4d_realization_read_only():
    """Get precalculated directional shear across maul for 4D data varying realization. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/precipitation/precalc_dir_shear_realization.nc"
    )


@pytest.fixture()
def precalc_direction_shear_4d_realization(
    precalc_direction_shear_4d_realization_read_only,
):
    """Get precalculated directional shear across maul for 4D data varying realization. It is safe to modify."""
    return precalc_direction_shear_4d_realization_read_only.copy()


@pytest.fixture()
def precalc_direction_shear_5d_read_only():
    """Get precalculated directional_shear_across maul for 5D data. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/precipitation/precalc_dir_shear_5d.nc")


@pytest.fixture()
def precalc_direction_shear_5d(precalc_direction_shear_5d_read_only):
    """Get precalculated directional shear across maul for 5D data. It is safe to modify."""
    return precalc_direction_shear_5d_read_only.copy()


@pytest.fixture
def dummy_cubelist_model_obs():
    """Set up the model-obv testing cubelist."""
    N_TIME = 36
    N_STATION = 28

    rng = np.random.default_rng(42)

    def make_cube(name, model_name, extra_coords=()):
        data = rng.normal(loc=285.0, scale=5.0, size=(N_TIME, N_STATION)).astype(
            np.float32
        )
        cube = Cube(data, units="K", attributes={"model_name": model_name})

        cube.long_name = name
        cube.add_dim_coord(
            DimCoord(
                np.arange(N_TIME, dtype=np.int64) * 3,
                standard_name="time",
                units="hours since 1970-01-01 00:00:00",
            ),
            0,
        )
        cube.add_dim_coord(
            DimCoord(
                np.arange(N_STATION, dtype=np.int32), long_name="station", units="1"
            ),
            1,
        )
        cube.add_aux_coord(
            AuxCoord(
                np.arange(N_TIME, dtype=np.float32) * 3,
                standard_name="forecast_period",
                units="hours",
            ),
            0,
        )
        cube.add_aux_coord(
            AuxCoord(
                np.array([f"STN{i:03d}" for i in range(N_STATION)]),
                long_name="Station_Name",
                units="unknown",
            ),
            1,
        )
        cube.add_aux_coord(
            AuxCoord(
                np.linspace(49.9, 58.6, N_STATION).astype(np.float32),
                standard_name="latitude",
                units="degrees",
            ),
            1,
        )
        cube.add_aux_coord(
            AuxCoord(
                np.linspace(-7.5, 1.7, N_STATION).astype(np.float32),
                standard_name="longitude",
                units="degrees",
            ),
            1,
        )
        cube.add_aux_coord(AuxCoord(np.array([0]), standard_name="realization"))
        for coord in extra_coords:
            cube.add_aux_coord(coord)

        return cube

    obs = make_cube("observed_temperature_at_screen_level", model_name="OBS")
    model_1 = make_cube(
        "air_temperature",
        model_name="model_a",
        extra_coords=[AuxCoord(np.array([1.5]), long_name="height", units="m")],
    )
    model_2 = make_cube(
        "air_temperature",
        model_name="model_b",
        extra_coords=[AuxCoord(np.array([1.5]), long_name="height", units="m")],
    )

    return CubeList([obs, model_1, model_2])


@pytest.fixture()
def make_cube_categorical_testing() -> Callable[[np.ndarray, str, str], Cube]:
    """Create test cube."""

    def _make_cube(data: np.ndarray, long_name: str, model_name: str):
        """Create basic 2D iris cube for testing functionality."""
        cube = iris.cube.Cube(
            np.array(data, dtype=float),
            long_name=long_name,
            dim_coords_and_dims=[
                (iris.coords.DimCoord([0, 1], long_name="latitude"), 0),
                (iris.coords.DimCoord([0, 1], long_name="longitude"), 1),
            ],
        )

        cube.attributes["model_name"] = model_name

        return cube

    return _make_cube


@pytest.fixture()
def make_cube_categorical_testing_with_time() -> Callable[[np.ndarray, str, str], Cube]:
    """Create test cube."""

    def _make_cube(data: np.ndarray, long_name: str, model_name: str):
        """Create basic 2D iris cube for testing functionality."""
        cube = iris.cube.Cube(
            np.array(data, dtype=float),
            long_name=long_name,
            dim_coords_and_dims=[
                (iris.coords.DimCoord([0, 1, 2], long_name="time"), 0),
                (iris.coords.DimCoord([0, 1], long_name="latitude"), 1),
                (iris.coords.DimCoord([0, 1], long_name="longitude"), 2),
            ],
        )

        cube.attributes["model_name"] = model_name

        return cube

    return _make_cube


def _make_test_cube_stations(
    shape: tuple[int, int],
    seed: int,
    long_name: str,
    standard_name: str | None = None,
    model_name: str | None = None,
    delta: float = 0,
):
    rng = np.random.default_rng(seed)

    fp = DimCoord(
        np.arange(shape[0]),
        standard_name="forecast_period",
        units="hours",
    )
    station = DimCoord(
        np.arange(shape[1]),
        long_name="station",
        units="no_unit",
    )

    station_name_coord = iris.coords.AuxCoord(
        points=np.array([f"st{i}" for i in range(shape[1])]),
        long_name="Station_Name",
        units="unknown",
    )

    latitude_coord = iris.coords.AuxCoord(
        points=delta + 50 + (0.5 * np.arange(shape[1])),
        standard_name="latitude",
        units="degrees",
    )

    longitude_coord = iris.coords.AuxCoord(
        points=delta + -5 + (0.2 * np.arange(shape[1])),
        standard_name="longitude",
        units="degrees",
    )

    data = rng.normal(loc=280, scale=5, size=shape)
    return Cube(
        data,
        long_name=long_name,
        standard_name=standard_name,
        units="K",
        dim_coords_and_dims=[(fp, 0), (station, 1)],
        attributes={"model_name": model_name},
        aux_coords_and_dims=[
            (station_name_coord, 1),
            (latitude_coord, 1),
            (longitude_coord, 1),
        ],
    )


def _add_time_coords(cube, day, hour_step=1):
    TIME_UNITS = cf_units.Unit("hours since 1970-01-01", calendar="360_day")
    """Add a per-row time coord (from 06Z) and a scalar frt (00Z) for 2024-01-<day>, in place."""
    frt = cftime.datetime(2024, 1, day, 0, calendar="360_day")
    start = frt + datetime.timedelta(hours=6)
    times = [
        start + datetime.timedelta(hours=hour_step * i) for i in range(cube.shape[0])
    ]
    cube.add_aux_coord(
        AuxCoord(TIME_UNITS.date2num(times), standard_name="time", units=TIME_UNITS),
        data_dims=0,
    )
    cube.add_aux_coord(
        AuxCoord(
            TIME_UNITS.date2num(frt),
            standard_name="forecast_reference_time",
            units=TIME_UNITS,
        )
    )
    return cube


def _make_obs_cubelist(**cube2_kwargs):
    """CubeList of two obs cubes (3 and 5 stations) on consecutive days.

    Extra kwargs (e.g. ``delta``) are passed to the second cube only.
    """
    OBS_NAME = "observed_temperature_at_screen_level"

    cube1 = _make_test_cube_stations(shape=(10, 3), seed=1, long_name=OBS_NAME)
    cube2 = _make_test_cube_stations(
        shape=(10, 5), seed=1, long_name=OBS_NAME, **cube2_kwargs
    )
    return CubeList([_add_time_coords(cube1, day=1), _add_time_coords(cube2, day=2)])


@pytest.fixture
def dummy_cubelist_obs_3_common_stations():
    """Obs CubeList with 3 stations in common at identical lat/lon."""
    return _make_obs_cubelist()


@pytest.fixture
def dummy_cubelist_obs_3_common_stations_latlon_in_tol():
    """Obs CubeList where the second cube's lat/lon is shifted by 0.009 (inside the tolerance)."""
    return _make_obs_cubelist(delta=0.009)


@pytest.fixture
def dummy_cubelist_obs_3_common_stations_latlon_outwith_tol():
    """Obs CubeList where the second cube's lat/lon is shifted by 0.1 (outside the tolerance)."""
    return _make_obs_cubelist(delta=0.1)


def _make_test_cube_multi_forecasts(
    shape: tuple[int, int, int],
    seed: int,
    long_name: str,
    standard_name: str | None = None,
    model_name: str | None = None,
):
    rng = np.random.default_rng(seed)

    frt = DimCoord(
        np.arange(shape[0]),
        standard_name="forecast_reference_time",
        units="hours since 1970-01-01",
    )
    fp = DimCoord(
        np.arange(shape[1]),
        standard_name="forecast_period",
        units="hours",
    )
    station = DimCoord(
        np.arange(shape[2]),
        long_name="station",
        units="no_unit",
    )

    station_name_coord = iris.coords.AuxCoord(
        points=np.array([f"st{i}" for i in range(shape[2])]),
        long_name="Station_Name",
        units="unknown",
    )

    latitude_coord = iris.coords.AuxCoord(
        points=rng.uniform(50.0, 55.0, size=shape[2]),
        standard_name="latitude",
        units="degrees",
    )

    longitude_coord = iris.coords.AuxCoord(
        points=rng.uniform(-5.0, -2.0, size=shape[2]),
        standard_name="longitude",
        units="degrees",
    )

    data = rng.normal(loc=280, scale=5, size=shape)

    return Cube(
        data,
        long_name=long_name,
        standard_name=standard_name,
        units="K",
        dim_coords_and_dims=[(frt, 0), (fp, 1), (station, 2)],
        attributes={"model_name": model_name},
        aux_coords_and_dims=[
            (station_name_coord, 2),
            (latitude_coord, 2),
            (longitude_coord, 2),
        ],
    )


@pytest.fixture
def dummy_cubelist_model_obs_multiple_forecasts():
    """CubeList of [obs_cube, model_cube] with forecast reference time."""
    obs_cube = _make_test_cube_multi_forecasts(
        shape=(2, 10, 12), seed=1, long_name="observed_temperature_at_screen_level"
    )
    model_cube = _make_test_cube_multi_forecasts(
        shape=(2, 10, 12),
        seed=2,
        long_name="temperature_at_screen_level",
        model_name="model_a",
    )
    return CubeList([obs_cube, model_cube])


@pytest.fixture()
def wind_cubelist_um():
    """UM wind cube list."""
    wind_cubelist = CubeList()

    wind_cubelist.append(
        Cube(
            3.5, standard_name="x_wind", long_name="eastward_wind_at_10m", units="m s-1"
        )
    )
    wind_cubelist.append(
        Cube(
            3.5,
            standard_name="y_wind",
            long_name="northward_wind_at_10m",
            units="m s-1",
        )
    )

    return wind_cubelist


@pytest.fixture()
def wind_cubelist_lfric():
    """LFRic wind cube list."""
    wind_cubelist = CubeList()

    wind_cubelist.append(
        Cube(3.5, var_name="wspd10m", long_name="wind_speed_at_10m", units="m s-1")
    )
    wind_cubelist.append(
        Cube(3.5, var_name="u10m", long_name="eastward_wind_at_10m", units="m s-1")
    )
    wind_cubelist.append(
        Cube(3.5, var_name="v10m", long_name="northward_wind_at_10m", units="m s-1")
    )

    return wind_cubelist


@pytest.fixture()
def wind_cubelist_observed():
    """Observed wind cube list."""
    wind_cubelist = CubeList()

    wind_cubelist.append(
        Cube(3.5, long_name="observed_wind_speed_at_10m", units="m s-1")
    )

    return wind_cubelist


@pytest.fixture()
def make_hinton_test_cubes() -> iris.cube.CubeList:
    """Create basic 2D iris cubes for testing hinton plot functionality."""
    cubes = iris.cube.CubeList()
    for c in [
        [[1, 2, 3, 4, 5, 6, 7, 8], "air_temperature_at_screen_level", "UM"],
        [[1.1, 3, 4, 3, 4, 6, 7.5, 8.9], "air_temperature_at_screen_level", "LF"],
        [[1, 2, 3, 4, 5, 6, 7, 8], "relative_humidity_at_screen_level", "UM"],
        [
            [1.1, 1.9, 3, 2.5, 4.5, 6.6, 7.1, 7.9],
            "relative_humidity_at_screen_level",
            "LF",
        ],
        [
            [1, 0, 0, 0, 1, 1, 1, 0],
            "significance_relative_humidity_at_screen_level",
            "None",
        ],
    ]:
        cube = iris.cube.Cube(
            np.array(c[0], dtype=float),
            long_name=c[1],
            dim_coords_and_dims=[
                (
                    iris.coords.DimCoord(range(len(c[0])), long_name="forecast_period"),
                    0,
                ),
            ],
        )
        cube.attributes["model_name"] = c[2]

        cubes.append(cube)

    return cubes


@pytest.fixture
def make_simple_1d_time_cube():
    """Make a minimal 1D cube with a single time-like dimension coordinate."""

    def _make_cube(points, name, units):
        coord = DimCoord(np.array(points, dtype=float), long_name=name, units=units)
        return Cube(np.zeros(len(points)), dim_coords_and_dims=[(coord, 0)])

    return _make_cube


@pytest.fixture
def make_frt_cube():
    """Make a (forecast_reference_time, forecast_period) cube with 2D time."""

    def _make_cube(frts, lead_times):
        frt = np.array(frts, dtype=float)
        fp = np.array(lead_times, dtype=float)
        frt_coord = DimCoord(
            frt,
            standard_name="forecast_reference_time",
            units="hours since 2026-01-01 00:00:00",
        )
        fp_coord = DimCoord(fp, standard_name="forecast_period", units="hours")
        time_coord = AuxCoord(
            frt[:, None] + fp[None, :],
            standard_name="time",
            units="hours since 2026-01-01 00:00:00",
        )
        return Cube(
            np.zeros((len(frt), len(fp))),
            dim_coords_and_dims=[(frt_coord, 0), (fp_coord, 1)],
            aux_coords_and_dims=[(time_coord, (0, 1))],
        )

    return _make_cube


@pytest.fixture
def make_multi_frt_cube():
    """Make a minimal (frt, forecast_period, grid_latitude, grid_longitude) cube.

    time is a 2D aux coord equal to forecast_reference_time + forecast_period.
    """
    TIME_UNITS = "hours since 1970-01-01 00:00:00"

    def _make(frts=(0, 12), lead_hours=(0, 1, 2), shape=(2, 2)):
        frt = np.array(frts, dtype=float)
        fp = np.array(lead_hours, dtype=float)
        lat = np.arange(shape[0], dtype=float)
        lon = np.arange(shape[1], dtype=float)
        cube = Cube(
            np.zeros((len(frt), len(fp), *shape)),
            dim_coords_and_dims=[
                (
                    DimCoord(
                        frt, standard_name="forecast_reference_time", units=TIME_UNITS
                    ),
                    0,
                ),
                (DimCoord(fp, standard_name="forecast_period", units="hours"), 1),
                (DimCoord(lat, standard_name="grid_latitude", units="degrees"), 2),
                (DimCoord(lon, standard_name="grid_longitude", units="degrees"), 3),
            ],
            aux_coords_and_dims=[
                (
                    AuxCoord(frt[:, None] + fp, standard_name="time", units=TIME_UNITS),
                    (0, 1),
                ),
            ],
        )
        cs = iris.coord_systems.RotatedGeogCS(
            grid_north_pole_latitude=37.5,
            grid_north_pole_longitude=177.5,
            ellipsoid=iris.coord_systems.GeogCS(6371229.0),
        )
        cube.coord("grid_latitude").coord_system = cs
        cube.coord("grid_longitude").coord_system = cs
        return cube

    return _make


@pytest.fixture
def mercator_cube():
    """10 km Mercator cube covering roughly 6W-2E, 49N-56N (the UK)."""
    mercator = iris.coord_systems.Mercator()
    x = iris.coords.DimCoord(
        np.arange(-700_000.0, 250_001.0, 10_000.0),
        standard_name="projection_x_coordinate",
        units="m",
        coord_system=mercator,
    )
    y = iris.coords.DimCoord(
        np.arange(6_250_000.0, 7_600_001.0, 10_000.0),
        standard_name="projection_y_coordinate",
        units="m",
        coord_system=mercator,
    )
    return iris.cube.Cube(
        np.zeros((y.shape[0], x.shape[0])),
        standard_name="air_temperature",
        units="K",
        dim_coords_and_dims=[(y, 0), (x, 1)],
    )


@pytest.fixture(scope="session")
def xwind_read_only() -> iris.cube.Cube:
    """Get regridded xwind to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/ageofair/aoa_in_rgd.nc", "x_wind")


@pytest.fixture()
def xwind(xwind_read_only) -> iris.cube.Cube:
    """Get regridded xwind to run tests on. It is safe to modify."""
    return xwind_read_only.copy()


@pytest.fixture()
def ywind_read_only() -> iris.cube.Cube:
    """Get regridded ywind to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/ageofair/aoa_in_rgd.nc", "y_wind")


@pytest.fixture()
def ywind(ywind_read_only) -> iris.cube.Cube:
    """Get regridded ywind to run tests on. It is safe to modify."""
    return ywind_read_only.copy()


@pytest.fixture()
def wwind_read_only() -> iris.cube.Cube:
    """Get regridded wwind to run tests on. It is NOT safe to modify."""
    return read.read_cube(
        "tests/test_data/ageofair/aoa_in_rgd.nc", "upward_air_velocity"
    )


@pytest.fixture()
def wwind(wwind_read_only) -> iris.cube.Cube:
    """Get regridded wwind to run tests on. It is safe to modify."""
    return wwind_read_only.copy()


@pytest.fixture
def make_mask(cube):
    """Create masks with optional model names."""

    def _make_mask(model_name=None):
        mask = filters.generate_mask(cube, "eq", 276)
        mask.data[mask.data == 0.0] = np.nan
        mask.data[~np.isnan(mask.data)] = 1.0

        if model_name is not None:
            mask.attributes["model_name"] = model_name

        return mask

    return _make_mask


@pytest.fixture
def make_field(cube):
    """Create fields with model names."""

    def _make_field(model_name):
        field = cube.copy()
        field.attributes["model_name"] = model_name
        return field

    return _make_field


@pytest.fixture()
def ERA5_pressure_read_only() -> iris.cube.Cube:
    """Get ERA5 pressure to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/curv/ERA5_pressure_for_CURV_calculation.nc")


@pytest.fixture()
def ERA5_pressure(ERA5_pressure_read_only) -> iris.cube.Cube:
    """Get ERA5 pressure to run tests on. It is safe to modify."""
    return ERA5_pressure_read_only.copy()


@pytest.fixture()
def CURV_default_read_only() -> iris.cube.Cube:
    """Get CURV KGO to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/curv/CURV_radius2000_defaults.nc")


@pytest.fixture()
def CURV_default(CURV_default_read_only) -> iris.cube.Cube:
    """Get CURV KGO to run tests on. It is safe to modify."""
    return CURV_default_read_only.copy()


@pytest.fixture()
def CURV_eight_points_read_only() -> iris.cube.Cube:
    """Get CURV 8 point KGO to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/curv/CURV_radius2000_points_toldefault.nc")


@pytest.fixture()
def CURV_eight_points(CURV_eight_points_read_only) -> iris.cube.Cube:
    """Get CURV 8 point KGO to run tests on. It is safe to modify."""
    return CURV_eight_points_read_only.copy()


@pytest.fixture()
def CURV_tol_read_only() -> iris.cube.Cube:
    """Get CURV tolerance KGO to run tests on. It is NOT safe to modify."""
    return read.read_cube("tests/test_data/curv/CURV_radius1000_points16_tol400.nc")


@pytest.fixture()
def CURV_tol(CURV_tol_read_only) -> iris.cube.Cube:
    """Get CURV tolerance KGO to run tests on. It is safe to modify."""
    return CURV_tol_read_only.copy()
