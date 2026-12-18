#!/usr/bin/env python3
"""Retrieve MetDB SONDE profiles and write CF-compliant NetCDF files."""

from __future__ import annotations

import argparse
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np

SUBTYPE = "SONDE"
DATA_SELECTION_COMPLETE_FIXED_LAND_TEMP = 2
MAX_PROFILE_LEVELS = 3500
LEVEL_ELEMENTS = (
    "LEVL_TIME_DSPLT",
    "LEVL_PESR",
    "LEVL_GPTL_HGHT",
    "LEVL_LTTD",
    "LEVL_LNGD",
    "LEVL_AIR_TMPR",
    "LEVL_RLTV_HUMDY",
    "LEVL_DEW_PONT_TMPR",
    "LEVL_WIND_DRCTN",
    "LEVL_WIND_SPED",
)
HEADER_ELEMENTS = (
    "WMO_BLCK_NMBR",
    "WMO_STTN_NMBR",
    "YEAR",
    "MNTH",
    "DAY",
    "HOUR",
    "MINT",
    "SCND",
    "LTTD",
    "LNGD",
    "RSND_ASCN_NMBR",
    "RSND_REL_NMBR",
    "LEVL_POSN_FLAG",
    "DATA_SLCTN",
    "LEVL_RPLTN_CONT",
)
FILL_VALUE = -9999.0
TIME_TIE_BREAK_SECONDS = 1e-6


class TruncatedProfileError(ValueError):
    """The reported level count exceeds the returned level capacity."""


@dataclass(frozen=True)
class SondeAscent:
    """A complete, level-aligned radiosonde ascent."""

    station_id: str
    launch_time: datetime
    launch_latitude: float
    launch_longitude: float
    ascent_number: int | None
    release_number: int | None
    data_selection: int
    level_count: int
    elapsed_time: np.ndarray
    time: np.ndarray
    pressure: np.ndarray
    height: np.ndarray
    temperature: np.ndarray
    relative_humidity: np.ndarray
    dewpoint: np.ndarray
    wind_direction: np.ndarray
    wind_speed: np.ndarray
    eastward_wind: np.ndarray
    northward_wind: np.ndarray
    latitude: np.ndarray
    longitude: np.ndarray
    range: np.ndarray
    azimuth: np.ndarray


def _scalar_int(record: Mapping[str, Any], name: str) -> int:
    """Read one integer scalar from a MetDB record."""
    value = record[name]
    if np.ma.is_masked(value):
        raise ValueError(f"MetDB field {name} is missing")
    return int(value)


def _scalar_float(record: Mapping[str, Any], name: str) -> float:
    """Read one floating-point scalar from a MetDB record."""
    value = record[name]
    if np.ma.is_masked(value):
        raise ValueError(f"MetDB field {name} is missing")
    return float(value)


def _optional_int(record: Mapping[str, Any], name: str) -> int | None:
    """Read an optional MetDB integer scalar."""
    value = record[name]
    if np.ma.is_masked(value):
        return None
    return int(value)


def _level_values(record: Mapping[str, Any], name: str, count: int) -> np.ndarray:
    """Return a level field as a fixed-length float array with NaN missing."""
    values = np.ma.asarray(record[name]).reshape(-1)
    if values.size < count:
        raise TruncatedProfileError(
            f"{name} returned {values.size} levels for a reported {count}-level profile"
        )
    return np.asarray(values[:count].filled(np.nan), dtype=float)


def _optional_level_values(
    record: Mapping[str, Any], name: str, count: int
) -> np.ndarray:
    """Return optional wind levels, using NaN when a record lacks the field."""
    field_names = getattr(getattr(record, "dtype", None), "names", None)
    if (field_names is not None and name not in field_names) or (
        field_names is None and name not in record
    ):
        return np.full(count, np.nan, dtype=float)
    return _level_values(record, name, count)


def record_to_ascent(
    record: Mapping[str, Any], *, max_levels: int = MAX_PROFILE_LEVELS
):
    """Convert one MetDB-like SONDE record to an aligned ascent."""
    level_count = _scalar_int(record, "LEVL_RPLTN_CONT")
    if level_count <= 0:
        raise ValueError("LEVL_RPLTN_CONT must be positive")
    if level_count > max_levels:
        raise TruncatedProfileError(
            f"Profile reports {level_count} levels but retrieval capacity is "
            f"{max_levels}"
        )

    launch_time = datetime(
        _scalar_int(record, "YEAR"),
        _scalar_int(record, "MNTH"),
        _scalar_int(record, "DAY"),
        _scalar_int(record, "HOUR"),
        _scalar_int(record, "MINT"),
        _scalar_int(record, "SCND"),
        tzinfo=UTC,
    )
    station_id = str(_scalar_int(record, "WMO_BLCK_NMBR")).zfill(2) + str(
        _scalar_int(record, "WMO_STTN_NMBR")
    ).zfill(3)
    launch_latitude = _scalar_float(record, "LTTD")
    launch_longitude = _scalar_float(record, "LNGD")
    elapsed = _level_values(record, "LEVL_TIME_DSPLT", level_count)
    pressure = _level_values(record, "LEVL_PESR", level_count) / 100.0
    height = _level_values(record, "LEVL_GPTL_HGHT", level_count)
    temperature = _level_values(record, "LEVL_AIR_TMPR", level_count)
    relative_humidity = _level_values(record, "LEVL_RLTV_HUMDY", level_count)
    dewpoint = _level_values(record, "LEVL_DEW_PONT_TMPR", level_count)
    wind_direction = _optional_level_values(record, "LEVL_WIND_DRCTN", level_count)
    wind_speed = _optional_level_values(record, "LEVL_WIND_SPED", level_count)
    eastward_wind = _optional_level_values(record, "WIND_U", level_count)
    northward_wind = _optional_level_values(record, "WIND_V", level_count)
    missing_components = ~np.isfinite(eastward_wind) | ~np.isfinite(northward_wind)
    if np.any(missing_components):
        direction = np.deg2rad(wind_direction[missing_components])
        eastward_wind[missing_components] = -wind_speed[missing_components] * np.sin(
            direction
        )
        northward_wind[missing_components] = -wind_speed[missing_components] * np.cos(
            direction
        )
    level_latitude = _level_values(record, "LEVL_LTTD", level_count)
    level_longitude = _level_values(record, "LEVL_LNGD", level_count)

    position_flag = _scalar_int(record, "LEVL_POSN_FLAG")
    if position_flag == 2:
        latitude = launch_latitude + level_latitude
        longitude = launch_longitude + level_longitude
    elif position_flag == 1:
        latitude = level_latitude
        longitude = level_longitude
    else:
        raise ValueError(f"Unsupported LEVL_POSN_FLAG {position_flag}")

    unix_epoch = datetime(1970, 1, 1, tzinfo=UTC)
    observation_time = np.asarray(
        (launch_time - unix_epoch).total_seconds() + elapsed,
        dtype=float,
    )
    observation_time[~np.isfinite(elapsed)] = np.nan
    trajectory_range, azimuth = _trajectory_from_launch(
        launch_latitude,
        launch_longitude,
        latitude,
        longitude,
    )

    return SondeAscent(
        station_id=station_id,
        launch_time=launch_time,
        launch_latitude=launch_latitude,
        launch_longitude=launch_longitude,
        ascent_number=_optional_int(record, "RSND_ASCN_NMBR"),
        release_number=_optional_int(record, "RSND_REL_NMBR"),
        data_selection=_scalar_int(record, "DATA_SLCTN"),
        level_count=level_count,
        elapsed_time=elapsed,
        time=observation_time,
        pressure=pressure,
        height=height,
        temperature=temperature,
        relative_humidity=relative_humidity,
        dewpoint=dewpoint,
        wind_direction=wind_direction,
        wind_speed=wind_speed,
        eastward_wind=eastward_wind,
        northward_wind=northward_wind,
        latitude=latitude,
        longitude=longitude,
        range=trajectory_range,
        azimuth=azimuth,
    )


def deduplicate_ascents(
    records: Sequence[Mapping[str, Any]], *, max_levels: int = MAX_PROFILE_LEVELS
):
    """Keep the most complete unique SELECT-2 ascent from MetDB records."""
    unique: dict[tuple[str, datetime, int], SondeAscent] = {}
    for record in records:
        ascent = record_to_ascent(record, max_levels=max_levels)
        if ascent.data_selection != DATA_SELECTION_COMPLETE_FIXED_LAND_TEMP:
            continue
        key = (
            ascent.station_id,
            ascent.launch_time,
            ascent.ascent_number,
        )
        previous = unique.get(key)
        if previous is None or ascent.level_count > previous.level_count:
            unique[key] = ascent
    return sorted(unique.values(), key=lambda ascent: ascent.launch_time)


def retrieval_elements(max_levels: int = MAX_PROFILE_LEVELS):
    """Return MetDB scalar and repeated element selections."""
    if not 1 <= max_levels <= 9000:
        raise ValueError("max_levels must be between 1 and 9000")
    return [*HEADER_ELEMENTS, (LEVEL_ELEMENTS, max_levels)]


def retrieve_sondes(
    contact: str,
    station_id: str,
    start: datetime,
    end: datetime,
    *,
    max_levels: int = MAX_PROFILE_LEVELS,
):
    """Retrieve unique complete fixed-land TEMP ascents from MetDB."""
    try:
        import metdb
    except ImportError as err:
        raise RuntimeError(
            "MetDB requires the SSS Python environment: "
            "/data/apps/sss/environments/default-current/bin/python"
        ) from err

    station_id = station_id.zfill(5)
    keywords = [
        f"START TIME {start.astimezone(UTC):%Y%m%d/%H%MZ}",
        f"END TIME {end.astimezone(UTC):%Y%m%d/%H%MZ}",
        f"PLATFORM {station_id}",
        f"SELECT {DATA_SELECTION_COMPLETE_FIXED_LAND_TEMP}",
    ]
    records = metdb.obs(
        contact,
        SUBTYPE,
        keywords=keywords,
        elements=retrieval_elements(max_levels),
        oneCall=True,
    )
    return deduplicate_ascents(records, max_levels=max_levels)


def ascent_filename(ascent: SondeAscent) -> str:
    """Return a deterministic NetCDF filename for an ascent."""
    ascent_token = (
        f"ascent{ascent.ascent_number}"
        if ascent.ascent_number is not None
        else "ascentunknown"
    )
    return (
        f"metdb-sonde_{ascent.station_id}_"
        f"{ascent.launch_time:%Y%m%dT%H%M%S}_{ascent_token}.nc"
    )


def _create_data_variable(dataset, name, values, *, standard_name, units, **attrs):
    """Create a CF data variable along the observation dimension."""
    variable = dataset.createVariable(
        name,
        "f4",
        ("observation",),
        fill_value=FILL_VALUE,
        zlib=True,
    )
    if standard_name is not None:
        variable.standard_name = standard_name
    variable.units = units
    for attr_name, attr_value in attrs.items():
        setattr(variable, attr_name, attr_value)
    variable.coordinates = "time"
    variable[:] = np.ma.masked_invalid(values)
    return variable


def _strictly_monotonic_time(values: np.ndarray) -> np.ndarray:
    """Tie-break duplicate level times while preserving their source offsets."""
    result = np.asarray(values, dtype=float).copy()
    finite_indices = np.flatnonzero(np.isfinite(result))
    if finite_indices.size < 2:
        return result
    source_previous = result[finite_indices[0]]
    output_previous = source_previous
    for index in finite_indices[1:]:
        if result[index] < source_previous:
            raise ValueError("LEVL_TIME_DSPLT must not decrease within an ascent")
        result[index] = max(
            result[index],
            output_previous + TIME_TIE_BREAK_SECONDS,
        )
        source_previous = values[index]
        output_previous = result[index]
    return result


def _trajectory_from_launch(
    launch_latitude: float,
    launch_longitude: float,
    latitude: np.ndarray,
    longitude: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Calculate great-circle range and initial bearing from launch."""
    radius = 6371229.0
    launch_latitude_rad = np.deg2rad(launch_latitude)
    launch_longitude_rad = np.deg2rad(launch_longitude)
    latitude_rad = np.deg2rad(latitude)
    longitude_rad = np.deg2rad(longitude)
    delta_latitude = latitude_rad - launch_latitude_rad
    delta_longitude = longitude_rad - launch_longitude_rad
    haversine = (
        np.sin(delta_latitude / 2.0) ** 2
        + np.cos(launch_latitude_rad)
        * np.cos(latitude_rad)
        * np.sin(delta_longitude / 2.0) ** 2
    )
    distance = (
        radius
        * 2.0
        * np.arctan2(
            np.sqrt(np.clip(haversine, 0.0, 1.0)),
            np.sqrt(np.maximum(0.0, 1.0 - haversine)),
        )
    )
    y = np.sin(delta_longitude) * np.cos(latitude_rad)
    x = np.cos(launch_latitude_rad) * np.sin(latitude_rad) - np.sin(
        launch_latitude_rad
    ) * np.cos(latitude_rad) * np.cos(delta_longitude)
    bearing = np.mod(np.rad2deg(np.arctan2(y, x)), 360.0)
    return distance, bearing


def write_ascent_netcdf(ascent: SondeAscent, output_dir: Path | str) -> Path:
    """Write one aligned radiosonde ascent to CF-compliant NetCDF."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / ascent_filename(ascent)

    with netCDF4.Dataset(output_path, "w", format="NETCDF4") as dataset:
        dataset.createDimension("observation", ascent.level_count)
        dataset.Conventions = "CF-1.8"
        ascent_label = (
            f"ascent {ascent.ascent_number}"
            if ascent.ascent_number is not None
            else "ascent number unavailable"
        )
        dataset.title = (
            f"MetDB SONDE profile for station {ascent.station_id}, {ascent_label}"
        )
        dataset.source = "MetDB subtype SONDE"
        dataset.institution = "Met Office"
        dataset.metdb_subtype = SUBTYPE
        dataset.DATA_SLCTN = np.int32(ascent.data_selection)
        dataset.station_id = ascent.station_id
        dataset.launch_time = ascent.launch_time.isoformat().replace("+00:00", "Z")
        dataset.launch_latitude = np.float64(ascent.launch_latitude)
        dataset.launch_longitude = np.float64(ascent.launch_longitude)
        if ascent.ascent_number is not None:
            dataset.ascent_number = np.int32(ascent.ascent_number)
        if ascent.release_number is not None:
            dataset.release_number = np.int32(ascent.release_number)
        dataset.level_count = np.int32(ascent.level_count)
        dataset.comment = (
            "Height is MetDB geopotential height in geopotential metres; "
            "it is not geometric altitude."
        )

        time_variable = dataset.createVariable(
            "time",
            "f8",
            ("observation",),
            fill_value=FILL_VALUE,
        )
        time_variable.standard_name = "time"
        time_variable.units = "seconds since 1970-01-01 00:00:00"
        time_variable.calendar = "standard"
        time_variable.comment = (
            "Launch time plus LEVL_TIME_DSPLT; duplicate timestamps are "
            "tie-broken by 1 microsecond for CSET/Iris compatibility."
        )
        time_variable[:] = np.ma.masked_invalid(_strictly_monotonic_time(ascent.time))

        elapsed = dataset.createVariable(
            "elapsed_time",
            "f4",
            ("observation",),
            fill_value=FILL_VALUE,
            zlib=True,
        )
        elapsed.long_name = "elapsed time since balloon launch"
        elapsed.units = "s"
        elapsed.coordinates = "time"
        elapsed[:] = np.ma.masked_invalid(ascent.elapsed_time)

        _create_data_variable(
            dataset,
            "height",
            ascent.height,
            standard_name="geopotential_height",
            units="m",
            long_name="geopotential height",
        )
        _create_data_variable(
            dataset,
            "air_pressure",
            ascent.pressure,
            standard_name="air_pressure",
            units="hPa",
        )
        _create_data_variable(
            dataset,
            "air_temperature",
            ascent.temperature,
            standard_name="air_temperature",
            units="K",
        )
        _create_data_variable(
            dataset,
            "dewpoint",
            ascent.dewpoint,
            standard_name="dew_point_temperature",
            units="K",
        )
        _create_data_variable(
            dataset,
            "relative_humidity",
            ascent.relative_humidity,
            standard_name="relative_humidity",
            units="%",
        )
        _create_data_variable(
            dataset,
            "wind_from_direction",
            ascent.wind_direction,
            standard_name="wind_from_direction",
            units="degree",
        )
        _create_data_variable(
            dataset,
            "wind_speed",
            ascent.wind_speed,
            standard_name="wind_speed",
            units="m s-1",
        )
        _create_data_variable(
            dataset,
            "eastward_wind",
            ascent.eastward_wind,
            standard_name="eastward_wind",
            units="m s-1",
        )
        _create_data_variable(
            dataset,
            "northward_wind",
            ascent.northward_wind,
            standard_name="northward_wind",
            units="m s-1",
        )
        _create_data_variable(
            dataset,
            "latitude",
            ascent.latitude,
            standard_name="latitude",
            units="degrees_north",
        )
        _create_data_variable(
            dataset,
            "longitude",
            ascent.longitude,
            standard_name="longitude",
            units="degrees_east",
        )
        _create_data_variable(
            dataset,
            "range",
            ascent.range,
            standard_name=None,
            units="m",
            long_name="range of balloon from launch site",
        )
        _create_data_variable(
            dataset,
            "azimuth",
            ascent.azimuth,
            standard_name=None,
            units="degree",
            long_name="bearing of balloon from launch site",
        )

    return output_path


def convert_station(
    station_id: str,
    start: datetime,
    end: datetime,
    output_dir: Path | str,
    *,
    contact: str | None = None,
) -> list[Path]:
    """Retrieve a date range and write one NetCDF file per unique ascent."""
    if end < start:
        raise ValueError("end must not be before start")
    contact = contact or f"{os.environ['USER']}@metoffice.gov.uk"
    ascents = retrieve_sondes(contact, station_id, start, end)
    return [write_ascent_netcdf(ascent, output_dir) for ascent in ascents]


def _parse_datetime(value: str, *, end_of_day: bool) -> datetime:
    """Parse ISO datetime input, expanding dates to UTC day boundaries."""
    try:
        parsed_date = date.fromisoformat(value)
        parsed = datetime.combine(
            parsed_date,
            time.max if end_of_day else time.min,
        )
    except ValueError:
        parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def main() -> None:
    """Run the standalone MetDB SONDE converter."""
    parser = argparse.ArgumentParser(
        description="Convert MetDB SONDE profiles to CF-compliant NetCDF."
    )
    parser.add_argument("--station", required=True, help="Five-digit WMO station ID")
    parser.add_argument("--start", required=True, help="Start ISO date or datetime")
    parser.add_argument("--end", required=True, help="End ISO date or datetime")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument(
        "--contact",
        default=f"{os.environ['USER']}@metoffice.gov.uk",
        help="Contact email sent with the MetDB request",
    )
    args = parser.parse_args()

    start = _parse_datetime(args.start, end_of_day=False)
    end = _parse_datetime(args.end, end_of_day=True)
    paths = convert_station(
        args.station,
        start,
        end,
        args.output_dir,
        contact=args.contact,
    )
    for path in paths:
        print(path)


if __name__ == "__main__":
    main()
