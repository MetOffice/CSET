"""Tests for the Vaisala radiosonde converter."""

import iris
import numpy as np
from utils.proc_radiosonde.proc_radiosonde import convert_vaisala, parse_vaisala

from CSET.operators.read import read_cubes


def _write_sounding(tmp_path):
    """Write a minimal representative Vaisala sounding."""
    path = tmp_path / "vaisala.txt"
    path.write_text(
        """Radiosonde data
    Sounding ID                                  example-id
    NATO format sounding ID                      202307040700-Test

Release data
    Station name                                 Test site
    Balloon release date and time                2023-07-04T07:00:09
    Release point latitude                       51.1 N
    Release point longitude                      1.4 E

Elapsed time\tTimeUTC\tP\tTemp\tRH\tDewp\tSpeed\tDir\tEcomp\tNcomp\tLat\tLon\tAscRate\tHeightMSL\tSpHum\tCompRng\tCompAz
s\thh:mm:ss\thPa\tC\t%\tC\tm/s\tdeg\tm/s\tm/s\tdeg\tdeg\tm/s\tm\tg/kg\tm\tdeg
0\t07:00:10\t1002.1\t14.2\t79.0\t10.6\t2.7\t227\t-2.0\t1.8\t51.1000\t1.4000\t0.0\t84\t7.971\t0\t0
1\t07:00:11\t1001.4\t13.9\t81.4\t10.8\t///\t///\t-2.1\t2.0\t51.1001\t1.4001\t4.5\t90\t8.076\t24\t67
""",
        encoding="latin-1",
    )
    return path


def test_parse_vaisala_selects_core_profile_variables(tmp_path):
    """Parse thermodynamic, position, height, and wind fields."""
    metadata, times, values = parse_vaisala(_write_sounding(tmp_path))

    assert metadata["Station name"] == "Test site"
    assert times.size == 2
    np.testing.assert_allclose(values["P"], [1002.1, 1001.4])
    np.testing.assert_allclose(values["Lat"], [51.1, 51.1001])
    assert np.isnan(values["Speed"][1])
    assert np.isnan(values["Dir"][1])


def test_parse_vaisala_handles_midnight_rollover(tmp_path):
    """Increment the profile date when UTC time crosses midnight."""
    path = _write_sounding(tmp_path)
    contents = path.read_text(encoding="latin-1")
    path.write_text(
        contents.replace("0\t07:00:10\t", "0\t23:59:59\t").replace(
            "1\t07:00:11\t", "1\t00:00:00\t"
        ),
        encoding="latin-1",
    )

    _, times, _ = parse_vaisala(path)

    assert times[1] - times[0] == 1


def test_convert_vaisala_writes_cf_cubes_readable_by_cset(tmp_path):
    """Write CF cubes accepted by the standard CSET reader."""
    source = _write_sounding(tmp_path)
    output = tmp_path / "sounding.nc"

    convert_vaisala(source, output)

    raw_cubes = iris.load(output)
    assert {cube.var_name for cube in raw_cubes} >= {
        "air_pressure",
        "air_temperature",
        "dewpoint",
        "relative_humidity",
        "latitude",
        "longitude",
        "height",
        "wind_speed",
        "wind_from_direction",
        "range",
        "azimuth",
    }
    pressure = raw_cubes.extract_cube("air_pressure")
    np.testing.assert_allclose(pressure.data, [100210.0, 100140.0])
    temperature = raw_cubes.extract_cube("air_temperature")
    np.testing.assert_allclose(temperature.data, [287.35, 287.05])

    cset_cubes = read_cubes(output, model_names="Test Radiosonde")
    names = {cube.var_name for cube in cset_cubes}
    assert "air_pressure" in names
    assert "dewpoint" in names
    assert all(
        cube.attributes["model_name"] == "Test Radiosonde" for cube in cset_cubes
    )
