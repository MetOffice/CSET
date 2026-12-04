#!/usr/bin/env python3

"""Convert Vaisala radiosonde text output to CSET-compatible NetCDF."""

from __future__ import annotations

import argparse
import re
from datetime import datetime, timedelta
from pathlib import Path

import iris
import iris.coords
import iris.cube
import numpy as np
from cf_units import Unit

VARIABLES = {
    "P": {
        "var_name": "air_pressure",
        "standard_name": "air_pressure",
        "units": "Pa",
        "scale": 100.0,
    },
    "Temp": {
        "var_name": "air_temperature",
        "standard_name": "air_temperature",
        "units": "K",
        "offset": 273.15,
    },
    "Dewp": {
        "var_name": "dewpoint",
        "standard_name": "dew_point_temperature",
        "units": "K",
        "offset": 273.15,
    },
    "RH": {
        "var_name": "relative_humidity",
        "standard_name": "relative_humidity",
        "units": "%",
    },
    "Lat": {
        "var_name": "latitude",
        "standard_name": "latitude",
        "units": "degrees_north",
    },
    "Lon": {
        "var_name": "longitude",
        "standard_name": "longitude",
        "units": "degrees_east",
    },
    "HeightMSL": {
        "var_name": "height",
        "standard_name": "altitude",
        "units": "m",
    },
    "AscRate": {
        "var_name": "upward_air_velocity",
        "standard_name": "upward_air_velocity",
        "units": "m s-1",
    },
    "Speed": {
        "var_name": "wind_speed",
        "standard_name": "wind_speed",
        "units": "m s-1",
    },
    "Dir": {
        "var_name": "wind_from_direction",
        "standard_name": "wind_from_direction",
        "units": "degree",
    },
    "Ecomp": {
        "var_name": "eastward_wind",
        "standard_name": "eastward_wind",
        "units": "m s-1",
    },
    "Ncomp": {
        "var_name": "northward_wind",
        "standard_name": "northward_wind",
        "units": "m s-1",
    },
    "CompRng": {
        "var_name": "range",
        "long_name": "range of balloon from launch site",
        "units": "m",
    },
    "CompAz": {
        "var_name": "azimuth",
        "long_name": "bearing of balloon from launch site",
        "units": "degree",
    },
}

REQUIRED_HEADERS = {"Elapsed time", "TimeUTC", *VARIABLES}


def _parse_coordinate(value: str) -> float:
    """Parse a Vaisala coordinate, including hemisphere suffixes."""
    match = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)\s*°?\s*([NSEW]?)", value.strip())
    if match is None:
        raise ValueError(f"Invalid Vaisala coordinate: {value!r}")
    coordinate = float(match.group(1))
    hemisphere = match.group(2).upper()
    if hemisphere in {"S", "W"}:
        coordinate *= -1.0
    return coordinate


def _parse_numeric(value: str) -> float:
    """Parse a Vaisala numeric field, treating slash fill as missing."""
    value = value.strip()
    if not value or set(value) == {"/"}:
        return np.nan
    return float(value)


def _parse_metadata(lines: list[str]) -> dict[str, str]:
    """Parse the labelled metadata before the profile table."""
    metadata = {}
    for line in lines:
        parts = re.split(r"\s{2,}", line.strip(), maxsplit=1)
        if len(parts) == 2:
            metadata[parts[0].strip()] = parts[1].strip()
    return metadata


def parse_vaisala(
    path: Path | str,
) -> tuple[dict[str, str], np.ndarray, dict[str, np.ndarray]]:
    """Parse supported variables from a Vaisala text sounding."""
    path = Path(path)
    lines = path.read_text(encoding="latin-1").splitlines()
    header_index = next(
        (
            index
            for index, line in enumerate(lines)
            if line.lstrip().startswith("Elapsed time\t")
        ),
        None,
    )
    if header_index is None:
        raise ValueError("Vaisala profile header was not found")

    headers = [column.strip() for column in lines[header_index].split("\t")]
    missing_headers = REQUIRED_HEADERS.difference(headers)
    if missing_headers:
        raise ValueError(
            "Vaisala profile is missing required columns: "
            + ", ".join(sorted(missing_headers))
        )
    column_indices = {name: index for index, name in enumerate(headers)}

    metadata = _parse_metadata(lines[:header_index])
    try:
        release_time = datetime.fromisoformat(metadata["Balloon release date and time"])
    except KeyError as err:
        raise ValueError("Vaisala release date and time were not found") from err
    except ValueError as err:
        raise ValueError("Vaisala release date and time are invalid") from err

    times = []
    values = {name: [] for name in VARIABLES}
    previous_clock = None
    profile_date = release_time.date()

    for line_number, line in enumerate(lines[header_index + 2 :], header_index + 3):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) != len(headers):
            raise ValueError(
                f"Malformed Vaisala profile row at line {line_number}: "
                f"expected {len(headers)} columns, found {len(fields)}"
            )

        try:
            clock = datetime.strptime(
                fields[column_indices["TimeUTC"]].strip(), "%H:%M:%S"
            ).time()
        except ValueError as err:
            raise ValueError(f"Invalid Vaisala UTC time at line {line_number}") from err
        if previous_clock is not None and clock < previous_clock:
            profile_date += timedelta(days=1)
        profile_time = datetime.combine(profile_date, clock)
        times.append(profile_time)
        previous_clock = clock

        for source_name, destination in values.items():
            try:
                destination.append(_parse_numeric(fields[column_indices[source_name]]))
            except ValueError as err:
                raise ValueError(
                    f"Invalid {source_name!r} value at line {line_number}: "
                    f"{fields[column_indices[source_name]].strip()!r}"
                ) from err

    if not times:
        raise ValueError("Vaisala profile contains no data rows")

    time_units = Unit("seconds since 1970-01-01 00:00:00")
    time_points = np.asarray(
        time_units.date2num(np.asarray(times, dtype=object)),
        dtype=float,
    )
    profile_values = {
        name: np.asarray(column, dtype=float) for name, column in values.items()
    }
    return metadata, time_points, profile_values


def _cube(
    values: np.ndarray,
    specification: dict[str, str | float],
    time_coord: iris.coords.DimCoord,
    attributes: dict[str, str | float],
) -> iris.cube.Cube:
    """Build one CF-named profile cube."""
    converted = values.copy()
    converted *= float(specification.get("scale", 1.0))
    converted += float(specification.get("offset", 0.0))

    cube = iris.cube.Cube(
        converted,
        units=str(specification["units"]),
        dim_coords_and_dims=[(time_coord.copy(), 0)],
    )
    standard_name = specification.get("standard_name")
    long_name = specification.get("long_name")
    if standard_name is not None:
        cube.standard_name = str(standard_name)
    else:
        cube.long_name = str(long_name)
    cube.var_name = str(specification["var_name"])
    cube.attributes.update(attributes)
    return cube


def convert_vaisala(path: Path | str, output_path: Path | str) -> Path:
    """Convert a Vaisala text sounding to a CSET-readable NetCDF file."""
    metadata, time_points, profile_values = parse_vaisala(path)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    latitude = _parse_coordinate(metadata["Release point latitude"])
    longitude = _parse_coordinate(metadata["Release point longitude"])
    attributes = {
        "Conventions": "CF-1.7",
        "title": metadata.get(
            "NATO format sounding ID",
            f"Radiosonde sounding from {metadata.get('Station name', 'unknown')}",
        ),
        "source": "Vaisala MW41 radiosonde text output",
        "station_name": metadata.get("Station name", "unknown"),
        "sounding_id": metadata.get("Sounding ID", "unknown"),
        "station_latitude": latitude,
        "station_longitude": longitude,
        "history": (
            f"{datetime.now().astimezone().isoformat()} converted by "
            "CSET proc_radiosonde"
        ),
    }

    time_coord = iris.coords.DimCoord(
        time_points,
        standard_name="time",
        units=Unit(
            "seconds since 1970-01-01 00:00:00",
            calendar="standard",
        ),
        var_name="time",
    )
    cubes = iris.cube.CubeList(
        _cube(profile_values[name], specification, time_coord, attributes)
        for name, specification in VARIABLES.items()
    )
    iris.save(cubes, output_path, zlib=True)
    return output_path


def main() -> None:
    """Run the Vaisala-to-NetCDF converter."""
    parser = argparse.ArgumentParser(
        description="Convert Vaisala radiosonde text output to CSET NetCDF."
    )
    parser.add_argument("input", type=Path, help="Vaisala text sounding")
    parser.add_argument("output", type=Path, help="Output NetCDF path")
    args = parser.parse_args()
    convert_vaisala(args.input, args.output)


if __name__ == "__main__":
    main()
