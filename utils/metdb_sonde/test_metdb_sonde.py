"""Tests for the standalone MetDB SONDE converter."""

from datetime import UTC, datetime

import netCDF4
import numpy as np
import pytest
from utils.metdb_sonde.metdb_sonde import (
    TruncatedProfileError,
    _optional_level_values,
    deduplicate_ascents,
    record_to_ascent,
    write_ascent_netcdf,
)


def _record(
    *,
    displacement_flag=2,
    count=3,
    ascent_number=663,
    minute=18,
):
    """Build a representative MetDB-like SONDE record."""
    capacity = count
    return {
        "WMO_BLCK_NMBR": 3,
        "WMO_STTN_NMBR": 808,
        "YEAR": 2026,
        "MNTH": 12,
        "DAY": 2,
        "HOUR": 11,
        "MINT": minute,
        "SCND": 4,
        "LTTD": 50.2184,
        "LNGD": -5.3275,
        "RSND_ASCN_NMBR": ascent_number,
        "RSND_REL_NMBR": 1,
        "LEVL_POSN_FLAG": displacement_flag,
        "DATA_SLCTN": 2,
        "LEVL_RPLTN_CONT": count,
        "LEVL_TIME_DSPLT": np.ma.array(
            [0.0, 10.0, 20.0][:capacity], mask=[False, False, False][:capacity]
        ),
        "LEVL_PESR": np.ma.array(
            [101180.0, 95000.0, 90000.0][:capacity],
            mask=[False, False, False][:capacity],
        ),
        "LEVL_GPTL_HGHT": np.ma.array(
            [87.0, 520.0, 1000.0][:capacity],
            mask=[False, False, False][:capacity],
        ),
        "LEVL_LTTD": np.ma.array(
            [0.0, 0.01, 0.02][:capacity]
            if displacement_flag == 2
            else [50.2184, 50.2284, 50.2384][:capacity],
            mask=[False, False, False][:capacity],
        ),
        "LEVL_LNGD": np.ma.array(
            [0.0, 0.02, 0.04][:capacity]
            if displacement_flag == 2
            else [-5.3275, -5.3075, -5.2875][:capacity],
            mask=[False, False, False][:capacity],
        ),
        "LEVL_AIR_TMPR": np.ma.array(
            [283.65, 280.0, 276.0][:capacity],
            mask=[False, False, False][:capacity],
        ),
        "LEVL_RLTV_HUMDY": np.ma.array(
            [80.0, 70.0, 60.0][:capacity],
            mask=[False, True, False][:capacity],
        ),
        "LEVL_DEW_PONT_TMPR": np.ma.array(
            [280.0, 275.0, 270.0][:capacity],
            mask=[False, False, False][:capacity],
        ),
        "LEVL_WIND_DRCTN": np.ma.array(
            [225.0, 230.0, 235.0][:capacity],
            mask=[False, False, False][:capacity],
        ),
        "LEVL_WIND_SPED": np.ma.array(
            [5.0, 6.0, 7.0][:capacity],
            mask=[False, False, False][:capacity],
        ),
        "WIND_U": np.ma.array(
            [3.0, 4.0, 5.0][:capacity],
            mask=[False, False, False][:capacity],
        ),
        "WIND_V": np.ma.array(
            [4.0, 5.0, 6.0][:capacity],
            mask=[False, False, False][:capacity],
        ),
    }


def test_displacement_positions_times_and_units():
    """Apply displacement coordinates and level time offsets."""
    ascent = record_to_ascent(_record())

    assert ascent.station_id == "03808"
    assert ascent.launch_time == datetime(2026, 12, 2, 11, 18, 4, tzinfo=UTC)
    assert ascent.time[1] - ascent.time[0] == 10.0
    np.testing.assert_allclose(ascent.pressure, [1011.8, 950.0, 900.0])
    np.testing.assert_allclose(ascent.latitude, [50.2184, 50.2284, 50.2384])
    np.testing.assert_allclose(ascent.longitude, [-5.3275, -5.3075, -5.2875])
    np.testing.assert_allclose(ascent.wind_direction, [225.0, 230.0, 235.0])
    np.testing.assert_allclose(ascent.wind_speed, [5.0, 6.0, 7.0])
    np.testing.assert_allclose(ascent.range[0], 0.0)
    assert np.all(ascent.range[1:] > 0.0)
    assert np.all((ascent.azimuth >= 0.0) & (ascent.azimuth < 360.0))
    assert np.isnan(ascent.relative_humidity[1])


def test_absolute_position_flag_is_preserved():
    """Use level latitude and longitude directly for flag one."""
    ascent = record_to_ascent(_record(displacement_flag=1))

    np.testing.assert_allclose(ascent.latitude, [50.2184, 50.2284, 50.2384])
    np.testing.assert_allclose(ascent.longitude, [-5.3275, -5.3075, -5.2875])


def test_unsupported_position_flag_is_rejected():
    """Reject position interpretations not documented by MetDB."""
    with pytest.raises(ValueError, match="Unsupported LEVL_POSN_FLAG"):
        record_to_ascent(_record(displacement_flag=3))


def test_truncated_profile_is_detected():
    """Reject a reported level count greater than returned capacity."""
    with pytest.raises(TruncatedProfileError, match="retrieval capacity"):
        record_to_ascent(_record(), max_levels=2)


def test_duplicate_ascent_keeps_most_complete_record():
    """Retain one ascent while preferring the record with most levels."""
    records = [
        _record(count=2),
        _record(count=3),
        {**_record(count=3), "DATA_SLCTN": 1},
    ]

    ascents = deduplicate_ascents(records)

    assert len(ascents) == 1
    assert ascents[0].level_count == 3


def test_deduplicate_ascents_honours_requested_capacity():
    """Apply the retrieval capacity consistently during deduplication."""
    ascents = deduplicate_ascents([_record(count=3)], max_levels=3)

    assert ascents[0].level_count == 3


def test_historical_record_without_ascent_number_is_supported(tmp_path):
    """Allow historical SONDE records with no ascent/release number."""
    record = _record()
    record["RSND_ASCN_NMBR"] = np.ma.masked
    record["RSND_REL_NMBR"] = np.ma.masked

    ascent = record_to_ascent(record)
    path = write_ascent_netcdf(ascent, tmp_path)

    assert ascent.ascent_number is None
    assert path.name.endswith("_ascentunknown.nc")
    with netCDF4.Dataset(path) as dataset:
        assert "ascent_number" not in dataset.ncattrs()


def test_netcdf_uses_cf_metadata_and_missing_values(tmp_path):
    """Write aligned CF metadata and preserve masked observations."""
    ascent = record_to_ascent(_record())

    path = write_ascent_netcdf(ascent, tmp_path)

    with netCDF4.Dataset(path) as dataset:
        assert dataset.Conventions == "CF-1.8"
        assert dataset.dimensions["observation"].size == 3
        assert dataset["height"].standard_name == "geopotential_height"
        assert dataset["height"].units == "m"
        assert dataset["air_pressure"].units == "hPa"
        assert dataset["air_temperature"].units == "K"
        assert dataset["wind_speed"].units == "m s-1"
        assert dataset["wind_from_direction"].units == "degree"
        np.testing.assert_allclose(dataset["wind_speed"][:], [5.0, 6.0, 7.0])
        assert dataset.station_id == "03808"
        assert dataset["relative_humidity"][1] is np.ma.masked
        np.testing.assert_allclose(dataset["air_pressure"][:], [1011.8, 950, 900])


def test_missing_metdb_winds_are_written_as_missing(tmp_path):
    """Keep historical SONDE records without wind fields usable."""
    record = _record()
    for name in ("LEVL_WIND_DRCTN", "LEVL_WIND_SPED", "WIND_U", "WIND_V"):
        record.pop(name)

    ascent = record_to_ascent(record)
    path = write_ascent_netcdf(ascent, tmp_path)

    assert np.isnan(ascent.wind_speed).all()
    with netCDF4.Dataset(path) as dataset:
        assert np.ma.getmaskarray(dataset["wind_speed"][:]).all()


def test_metdb_components_are_derived_from_speed_and_direction():
    """Derive vectors when the MetDB schema only supplies speed/direction."""
    record = _record()
    record.pop("WIND_U")
    record.pop("WIND_V")

    ascent = record_to_ascent(record)

    np.testing.assert_allclose(
        ascent.eastward_wind,
        -ascent.wind_speed * np.sin(np.deg2rad(ascent.wind_direction)),
    )
    np.testing.assert_allclose(
        ascent.northward_wind,
        -ascent.wind_speed * np.cos(np.deg2rad(ascent.wind_direction)),
    )


def test_optional_values_support_numpy_structured_record():
    """Handle structured NumPy records returned by MetDB."""
    record = np.zeros(1, dtype=[("LEVL_WIND_SPED", "f4", (3,))])[0]

    assert np.isnan(_optional_level_values(record, "WIND_U", 3)).all()
    np.testing.assert_array_equal(
        _optional_level_values(record, "LEVL_WIND_SPED", 3), [0.0, 0.0, 0.0]
    )


def test_netcdf_time_tie_breaks_duplicate_offsets(tmp_path):
    """Make duplicate level times strictly monotonic for Iris."""
    record = _record()
    record["LEVL_TIME_DSPLT"] = np.ma.array([0.0, 0.0, 0.0])
    ascent = record_to_ascent(record)

    path = write_ascent_netcdf(ascent, tmp_path)

    with netCDF4.Dataset(path) as dataset:
        stored_time = dataset["time"][:]
        assert np.all(np.diff(stored_time) > 0.0)
        np.testing.assert_array_equal(dataset["elapsed_time"][:], [0.0, 0.0, 0.0])
