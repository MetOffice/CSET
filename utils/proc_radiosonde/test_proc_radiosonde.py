"""Tests for the Vaisala radiosonde converter."""

import zipfile
from datetime import datetime

import iris
import numpy as np
from cf_units import Unit
from utils.proc_radiosonde.proc_radiosonde import (
    convert_mwx,
    convert_vaisala,
    parse_mwx,
    parse_vaisala,
)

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


def _write_mwx(tmp_path):
    """Write a minimal representative Vaisala MWX archive."""
    path = tmp_path / "vaisala.mwx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "Soundings.xml",
            """<Soundings>
  <Row IdPk="sounding-id" BeginTime="2023-07-04T08:00:09"
       LaunchTime="100.0" StationName="Reading"
       Latitude="51.4" Longitude="-0.9" SoftwareVersion="MW41 2.11.0" />
</Soundings>""",
        )
        archive.writestr(
            "Radiosondes.xml",
            '<Radiosondes><Row SoundingIdPk="sounding-id" '
            'SerialNbr="R5040910" SondeFamily="RS41" /></Radiosondes>',
        )
        archive.writestr(
            "SynchronizedSoundingData.xml",
            """<SynchronizedSoundingData>
  <Row SoundingIdPk="sounding-id" RadioRxTimePk="100.0"
       Pressure="1000.0" Temperature="293.15" Humidity="80"
       WindDir="225" WindSpeed="5.0" WindNorth="3.0" WindEast="4.0"
       Height="70" Latitude="51.4" Longitude="-0.9" North="0" East="0" />
  <Row SoundingIdPk="sounding-id" RadioRxTimePk="102.0"
       Pressure="990.0" Temperature="291.15" Humidity="75"
       WindDir="230" WindSpeed="6.0" WindNorth="4.0" WindEast="5.0"
       Height="80" Latitude="51.4001" Longitude="-0.8999"
       North="10" East="7" />
</SynchronizedSoundingData>""",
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


def test_parse_vaisala_rolls_first_row_after_midnight_release(tmp_path):
    """Anchor the first row to elapsed time when release crosses midnight."""
    path = _write_sounding(tmp_path)
    contents = path.read_text(encoding="latin-1")
    contents = (
        contents.replace("2023-07-04T07:00:09", "2023-07-04T23:59:59")
        .replace("0\t07:00:10\t", "1\t00:00:00\t")
        .replace("1\t07:00:11\t", "2\t00:00:01\t")
    )
    path.write_text(contents, encoding="latin-1")

    _, times, _ = parse_vaisala(path)

    time_units = Unit("seconds since 1970-01-01 00:00:00")
    assert times[0] == time_units.date2num(datetime(2023, 7, 5, 0, 0, 0))
    assert times[1] - times[0] == 1


def test_parse_vaisala_allows_sources_without_wind_columns(tmp_path):
    """Keep thermodynamic profile conversion working when source winds are absent."""
    path = _write_sounding(tmp_path)
    lines = path.read_text(encoding="latin-1").splitlines()
    header_index = next(
        index for index, line in enumerate(lines) if line.startswith("Elapsed time\t")
    )
    headers = lines[header_index].split("\t")
    keep_indices = [
        index
        for index, name in enumerate(headers)
        if name not in {"Speed", "Dir", "Ecomp", "Ncomp"}
    ]
    for index in range(header_index, len(lines)):
        if "\t" in lines[index]:
            fields = lines[index].split("\t")
            lines[index] = "\t".join(fields[field] for field in keep_indices)
    path.write_text("\n".join(lines), encoding="latin-1")

    _, _, values = parse_vaisala(path)

    assert np.isnan(values["Speed"]).all()
    assert np.isnan(values["Dir"]).all()
    np.testing.assert_allclose(values["Temp"], [14.2, 13.9])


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
        "balloon_ascent_rate",
    }
    pressure = raw_cubes.extract_cube("air_pressure")
    np.testing.assert_allclose(pressure.data, [100210.0, 100140.0])
    temperature = raw_cubes.extract_cube("air_temperature")
    np.testing.assert_allclose(temperature.data, [287.35, 287.05])
    ascent_rate = raw_cubes.extract_cube("balloon_ascent_rate")
    assert ascent_rate.standard_name is None
    assert ascent_rate.long_name == "balloon ascent rate"

    cset_cubes = read_cubes(output, model_names="Test Radiosonde")
    names = {cube.var_name for cube in cset_cubes}
    assert "air_pressure" in names
    assert "dewpoint" in names
    assert all(
        cube.attributes["model_name"] == "Test Radiosonde" for cube in cset_cubes
    )


def test_parse_mwx_uses_synchronized_profile(tmp_path):
    """Parse thermodynamic, wind, position, and trajectory MWX fields."""
    metadata, times, values = parse_mwx(_write_mwx(tmp_path))

    assert metadata["Station name"] == "Reading"
    assert metadata["Sonde serial number"] == "R5040910"
    assert times[1] - times[0] == 2.0
    np.testing.assert_allclose(values["P"], [1000.0, 990.0])
    np.testing.assert_allclose(values["Temp"], [20.0, 18.0])
    np.testing.assert_allclose(values["Speed"], [5.0, 6.0])
    np.testing.assert_allclose(values["Dir"], [225.0, 230.0])
    np.testing.assert_allclose(values["CompRng"], [0.0, np.hypot(7.0, 10.0)])
    assert values["Dewp"][0] < values["Temp"][0]


def test_convert_mwx_writes_cset_readable_netcdf(tmp_path):
    """Convert an MWX archive to standard profile cubes."""
    output = tmp_path / "mwx.nc"

    convert_mwx(_write_mwx(tmp_path), output)

    cubes = read_cubes(output, model_names="Reading Radiosonde")
    names = {cube.var_name for cube in cubes}

    assert {
        "air_pressure",
        "air_temperature",
        "dewpoint",
        "relative_humidity",
        "latitude",
        "longitude",
        "height",
        "wind_speed",
        "range",
        "azimuth",
    } <= names
