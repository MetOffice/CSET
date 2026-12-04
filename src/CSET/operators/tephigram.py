# © Crown copyright, Met Office (2022-2026) and CSET contributors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0

"""Tephigram plotting for radiosonde and model profiles."""

from __future__ import annotations

import datetime
import logging

import iris
import iris.cube
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter

from CSET._common import get_recipe_metadata, slugify
from CSET.operators._utils import get_cube_yxcoordname
from CSET.operators.regrid import (
    regrid_to_single_point,
    transform_lat_long_points,
)

logger = logging.getLogger(__name__)


def _first_cube(cubes):
    """Return the first cube from a cube or CubeList."""
    if isinstance(cubes, iris.cube.Cube):
        return cubes
    if isinstance(cubes, iris.cube.CubeList) and cubes:
        return cubes[0]
    raise ValueError("A tephigram profile cube is missing")


def _cube_launch_datetime(cube):
    """Get the launch/first valid time from an observation cube."""
    if not cube.coords("time"):
        return None
    time_coord = cube.coord("time")
    if time_coord.units.is_time_reference():
        points = time_coord.units.num2date(time_coord.points)
        return points[0]
    return None


def _nearest_time_slice(cube, launch_datetime):
    """Select the model profile nearest to the radiosonde launch time."""
    if launch_datetime is None or not cube.coords("time"):
        return cube

    time_coord = cube.coord("time")
    if time_coord.shape[0] == 1:
        return cube

    model_times = time_coord.units.num2date(time_coord.points)
    if isinstance(launch_datetime, datetime.datetime):
        launch_datetime = launch_datetime.replace(tzinfo=None)

    def _naive_timestamp(value):
        parts = (
            getattr(value, "year", None),
            getattr(value, "month", None),
            getattr(value, "day", None),
            getattr(value, "hour", 0),
            getattr(value, "minute", 0),
            getattr(value, "second", 0),
        )
        if all(part is not None for part in parts):
            return datetime.datetime(*parts).timestamp()
        return np.inf

    launch_timestamp = _naive_timestamp(launch_datetime)
    time_index = int(
        np.argmin(
            [abs(_naive_timestamp(value) - launch_timestamp) for value in model_times]
        )
    )
    time_dim = cube.coord_dims("time")
    if not time_dim:
        return cube
    slicer = [slice(None)] * cube.ndim
    slicer[time_dim[0]] = time_index
    return cube[tuple(slicer)]


def _cube_profile(cube, launch_datetime=None):
    """Flatten a profile cube, selecting nearest model time if needed."""
    cube = _first_cube(cube)
    cube = _nearest_time_slice(cube, launch_datetime)
    values = np.asarray(cube.data).squeeze()
    return np.asarray(values, dtype=float).reshape(-1)


def _launch_position(obs_latitude, obs_longitude, obs_pressure=None):
    """Get the launch latitude/longitude from radiosonde profile data."""
    latitude = None
    longitude = None

    if isinstance(obs_pressure, (iris.cube.Cube, iris.cube.CubeList)):
        pressure_cube = _first_cube(obs_pressure)
        for attr_name in ("station_latitude", "latitude", "geospatial_lat"):
            value = pressure_cube.attributes.get(attr_name)
            if value is not None:
                try:
                    latitude = float(value)
                    break
                except (TypeError, ValueError):
                    pass
        for attr_name in ("station_longitude", "longitude", "geospatial_lon"):
            value = pressure_cube.attributes.get(attr_name)
            if value is not None:
                try:
                    longitude = float(value)
                    break
                except (TypeError, ValueError):
                    pass

    if isinstance(obs_latitude, (iris.cube.Cube, iris.cube.CubeList)):
        latitude_cube = _first_cube(obs_latitude)
        latitude_values = np.asarray(latitude_cube.data).squeeze().reshape(-1)
        latitude_values = latitude_values[np.isfinite(latitude_values)]
        if latitude_values.size:
            latitude = float(latitude_values[0]) if latitude is None else latitude

    if isinstance(obs_longitude, (iris.cube.Cube, iris.cube.CubeList)):
        longitude_cube = _first_cube(obs_longitude)
        longitude_values = np.asarray(longitude_cube.data).squeeze().reshape(-1)
        longitude_values = longitude_values[np.isfinite(longitude_values)]
        if longitude_values.size:
            longitude = float(longitude_values[0]) if longitude is None else longitude

    if latitude is not None and not -90.0 <= latitude <= 90.0:
        latitude = None
    if longitude is not None and not -180.0 <= longitude <= 180.0:
        longitude = None

    return latitude, longitude


def _cube_time_seconds(cube):
    """Return absolute time-coordinate values in seconds."""
    if not cube.coords("time"):
        return None
    time_coord = cube.coord("time")
    points = np.asarray(time_coord.points, dtype=float).reshape(-1)
    try:
        datetimes = time_coord.units.num2date(points)
        seconds = np.asarray(
            [
                datetime.datetime(
                    getattr(value, "year", 1970),
                    getattr(value, "month", 1),
                    getattr(value, "day", 1),
                    getattr(value, "hour", 0),
                    getattr(value, "minute", 0),
                    getattr(value, "second", 0),
                )
                .replace(tzinfo=datetime.UTC)
                .timestamp()
                for value in datetimes
            ],
            dtype=float,
        )
        return seconds
    except (TypeError, ValueError):
        return points


def _observed_time_seconds(obs_time):
    """Return observation time values as absolute Unix-like seconds."""
    if isinstance(obs_time, (iris.cube.Cube, iris.cube.CubeList)):
        cube = _first_cube(obs_time)
        time_coord = cube.coord("time")
        points = np.asarray(time_coord.points, dtype=float).reshape(-1)
        datetimes = time_coord.units.num2date(points)
        seconds = np.asarray(
            [
                datetime.datetime(
                    getattr(value, "year", 1970),
                    getattr(value, "month", 1),
                    getattr(value, "day", 1),
                    getattr(value, "hour", 0),
                    getattr(value, "minute", 0),
                    getattr(value, "second", 0),
                )
                .replace(tzinfo=datetime.UTC)
                .timestamp()
                for value in datetimes
            ],
            dtype=float,
        )
        return seconds
    values = np.asarray(obs_time, dtype=float).reshape(-1)
    return values


def _log_pressure_interpolate(profile_pressure, profile_values, target_pressure):
    """Linearly interpolate a profile in log-pressure, without extrapolation."""
    pressure = np.asarray(profile_pressure, dtype=float).reshape(-1)
    values = np.asarray(profile_values, dtype=float).reshape(-1)
    targets = np.asarray(target_pressure, dtype=float).reshape(-1)
    common_size = min(pressure.size, values.size)
    pressure = pressure[:common_size]
    values = values[:common_size]

    valid = np.isfinite(pressure) & np.isfinite(values) & (pressure > 0.0)
    pressure = pressure[valid]
    values = values[valid]
    if pressure.size < 2:
        return np.full(targets.size, np.nan, dtype=float)

    order = np.argsort(pressure)
    pressure = pressure[order]
    values = values[order]
    log_pressure = np.log(pressure)

    result = np.full(targets.size, np.nan, dtype=float)
    valid_targets = (
        np.isfinite(targets)
        & (targets > 0.0)
        & (targets >= pressure.min())
        & (targets <= pressure.max())
    )
    if np.any(valid_targets):
        result[valid_targets] = np.interp(
            np.log(targets[valid_targets]),
            log_pressure,
            values,
        )
    return result


def _nearest_grid_indices(cube, latitudes, longitudes):
    """Return changing nearest horizontal grid indices for real-world positions."""
    y_coord, x_coord = get_cube_yxcoordname(cube)
    y_values = np.asarray(cube.coord(y_coord).points, dtype=float).reshape(-1)
    x_values = np.asarray(cube.coord(x_coord).points, dtype=float).reshape(-1)
    coord_system = cube.coord(x_coord).coord_system

    if isinstance(coord_system, iris.coord_systems.RotatedGeogCS):
        rotated_lats = np.empty(latitudes.size, dtype=float)
        rotated_lons = np.empty(longitudes.size, dtype=float)
        for index, (latitude, longitude) in enumerate(
            zip(latitudes, longitudes, strict=True)
        ):
            rotated_lon, rotated_lat = transform_lat_long_points(
                longitude,
                latitude,
                cube,
            )
            rotated_lats[index] = rotated_lat
            rotated_lons[index] = rotated_lon
        latitude_values = rotated_lats
        longitude_values = rotated_lons
    else:
        latitude_values = latitudes
        if np.asarray(y_values).size and np.asarray(x_values).size:
            pass
        if np.max(x_values) > 180.0:
            longitude_values = np.mod(longitudes, 360.0)
        else:
            longitude_values = np.mod(longitudes + 180.0, 360.0) - 180.0

    y_indices = np.asarray(
        [int(np.argmin(np.abs(y_values - latitude))) for latitude in latitude_values],
        dtype=int,
    )
    x_indices = np.asarray(
        [
            int(np.argmin(np.abs(x_values - longitude)))
            for longitude in longitude_values
        ],
        dtype=int,
    )
    y_separation = np.asarray(
        [
            float(abs(y_values[y_index] - latitude))
            for y_index, latitude in zip(y_indices, latitude_values, strict=True)
        ]
    )
    x_separation = np.asarray(
        [
            float(abs(x_values[x_index] - longitude))
            for x_index, longitude in zip(x_indices, longitude_values, strict=True)
        ]
    )
    return y_indices, x_indices, y_separation, x_separation


def _cube_vertical_profile(cube, time_index, y_index, x_index):
    """Extract one vertical profile from a model cube without fixed axis assumptions."""
    data = np.asarray(cube.data, dtype=float)
    index = [slice(None)] * data.ndim

    time_dims = cube.coord_dims("time") if cube.coords("time") else ()
    if time_dims:
        index[time_dims[0]] = time_index

    y_coord, x_coord = get_cube_yxcoordname(cube)
    y_dims = cube.coord_dims(y_coord)
    x_dims = cube.coord_dims(x_coord)
    if y_dims:
        index[y_dims[0]] = y_index
    if x_dims:
        index[x_dims[0]] = x_index

    profile = np.asarray(data[tuple(index)], dtype=float).reshape(-1)
    return profile


def _coord_vertical_profile(cube, coord_name, time_index, y_index, x_index):
    """Extract a coordinate profile aligned to the selected grid column."""
    coordinate = cube.coord(coord_name)
    points = np.asarray(coordinate.points)
    coord_dims = cube.coord_dims(coord_name)
    if not coord_dims:
        return points.reshape(-1)

    index = [slice(None)] * points.ndim
    time_dims = cube.coord_dims("time") if cube.coords("time") else ()
    y_coord, x_coord = get_cube_yxcoordname(cube)
    y_dims = cube.coord_dims(y_coord)
    x_dims = cube.coord_dims(x_coord)
    for point_axis, cube_axis in enumerate(coord_dims):
        if time_dims and cube_axis == time_dims[0]:
            index[point_axis] = time_index
        elif y_dims and cube_axis == y_dims[0]:
            index[point_axis] = y_index
        elif x_dims and cube_axis == x_dims[0]:
            index[point_axis] = x_index
    return np.asarray(points[tuple(index)]).reshape(-1)


def _cube_model_profile_pressure(
    cube,
    exner_profile,
    y_index=None,
    x_index=None,
    time_index=0,
):
    """Get one grid/time model pressure profile in hPa."""
    for candidate in ("pressure", "air_pressure"):
        if cube.coords(candidate):
            coordinate = cube.coord(candidate)
            pressure = np.asarray(
                _coord_vertical_profile(
                    cube,
                    candidate,
                    time_index,
                    y_index,
                    x_index,
                ),
                dtype=float,
            )
            if coordinate.units.is_convertible("Pa") or coordinate.units.is_convertible(
                "hPa"
            ):
                pressure = coordinate.units.convert(pressure, "hPa")
            return pressure

    if exner_profile is not None:
        exner_profile = np.asarray(exner_profile, dtype=float).reshape(-1)
        if exner_profile.size:
            return _exner_to_pressure_hpa(exner_profile)

    raise ValueError("Model pressure cannot be determined")


def _pressure_profile(cube, launch_datetime=None):
    """Get pressure values from a cube coordinate or pressure cube."""
    if isinstance(cube, (iris.cube.Cube, iris.cube.CubeList)):
        cube = _first_cube(cube)
        cube = _nearest_time_slice(cube, launch_datetime)
        if cube.coords("pressure"):
            values = np.asarray(cube.coord("pressure").points)
            units = cube.coord("pressure").units
        elif cube.coords("air_pressure"):
            values = np.asarray(cube.coord("air_pressure").points)
            units = cube.coord("air_pressure").units
        else:
            values = np.asarray(cube.data).squeeze()
            units = cube.units
    else:
        values = np.asarray(cube, dtype=float).squeeze()
        units = None

    values = values.reshape(-1)
    if units is not None:
        try:
            if units.is_convertible("Pa") or units.is_convertible("hPa"):
                values = units.convert(values, "hPa")
        except (TypeError, ValueError):
            pass
    elif values.size and np.nanmax(np.abs(values)) > 2000.0:
        values = values / 100.0
    return values


def _profile_values(cube, launch_datetime=None):
    """Return one profile in pressure-order dimensions for a model cube."""
    cube = _first_cube(cube)
    cube = _nearest_time_slice(cube, launch_datetime)
    values = np.asarray(cube.data).squeeze()
    return values.reshape(-1)


def _temperature_to_celsius(cube_or_values):
    """Convert temperature-like values or cubes to Celsius."""
    if isinstance(cube_or_values, (iris.cube.Cube, iris.cube.CubeList)):
        cube = _first_cube(cube_or_values)
        values = np.asarray(cube.data).squeeze().reshape(-1)
        units = cube.units
    else:
        values = np.asarray(cube_or_values, dtype=float).squeeze().reshape(-1)
        units = None

    if units is not None:
        try:
            if units.is_convertible("K"):
                values = units.convert(values, "degC")
        except (TypeError, ValueError):
            pass
    elif values.size and np.nanmax(np.abs(values)) > 150.0:
        values = values - 273.15
    return np.asarray(values, dtype=float).reshape(-1)


def _potential_temperature_to_celsius(potential_temperature, exner):
    """Convert model potential temperature and Exner pressure to Celsius."""
    if isinstance(potential_temperature, (iris.cube.Cube, iris.cube.CubeList)):
        cube = _first_cube(potential_temperature)
        theta = np.asarray(cube.data).squeeze().reshape(-1).astype(float)
        if cube.units.is_convertible("degC"):
            try:
                theta = cube.units.convert(theta, "K")
            except (TypeError, ValueError):
                pass
    else:
        theta = np.asarray(potential_temperature, dtype=float).reshape(-1)
    exner_values = np.asarray(exner, dtype=float).reshape(-1)
    exner_values = exner_values[: theta.size]
    valid = np.isfinite(exner_values)
    temperature_k = np.full(theta.size, np.nan, dtype=float)
    temperature_k[valid] = theta[valid] * exner_values[valid]
    return temperature_k - 273.15


def _exner_to_pressure_hpa(exner):
    """Convert dimensionless Exner pressure to hPa."""
    exner_values = np.asarray(exner, dtype=float).reshape(-1)
    kappa = 287.05 / 1005.0
    pressure_pa = 100000.0 * np.power(exner_values, 1.0 / kappa)
    return pressure_pa / 100.0


def collocate_model_trajectory(
    temperature_cube,
    humidity_cube,
    exner_cube,
    pressure_cube,
    obs_pressure,
    obs_latitude,
    obs_longitude,
    obs_time,
):
    """Collocate model temperature/dewpoint along an observed radiosonde trajectory."""
    temperature_cube = _first_cube(temperature_cube)
    humidity_cube = _first_cube(humidity_cube)
    exner_cube = _first_cube(exner_cube) if exner_cube is not None else None
    pressure_cube = _first_cube(pressure_cube) if pressure_cube is not None else None

    pressure = _pressure_to_hpa(obs_pressure)
    latitudes = np.asarray(obs_latitude, dtype=float).reshape(-1)
    longitudes = np.asarray(obs_longitude, dtype=float).reshape(-1)
    observation_times = _observed_time_seconds(obs_time)

    common_size = min(
        pressure.size,
        latitudes.size,
        longitudes.size,
        observation_times.size,
    )
    pressure = pressure[:common_size]
    latitudes = latitudes[:common_size]
    longitudes = longitudes[:common_size]
    observation_times = observation_times[:common_size]
    valid = (
        np.isfinite(pressure)
        & (pressure > 0.0)
        & np.isfinite(latitudes)
        & np.isfinite(longitudes)
        & np.isfinite(observation_times)
    )

    model_times = _cube_time_seconds(temperature_cube)
    model_time_missing = model_times is None
    if model_times is None:
        model_times = np.asarray([0.0])
        observation_times = observation_times - observation_times.min()
    if model_times.size < 1:
        raise ValueError("Model time coordinates are unavailable")

    out_of_range_count = 0

    temperature_profile = np.full(common_size, np.nan, dtype=float)
    dewpoint_profile = np.full(common_size, np.nan, dtype=float)
    model_sampling_times = np.full(common_size, np.nan, dtype=float)
    y_indices = np.full(common_size, -1, dtype=int)
    x_indices = np.full(common_size, -1, dtype=int)
    y_separation = np.full(common_size, np.nan, dtype=float)
    x_separation = np.full(common_size, np.nan, dtype=float)

    y_idx, x_idx, y_sep, x_sep = _nearest_grid_indices(
        temperature_cube,
        latitudes[valid],
        longitudes[valid],
    )
    valid_indices = np.flatnonzero(valid)
    y_indices[valid_indices] = y_idx
    x_indices[valid_indices] = x_idx
    y_separation[valid_indices] = y_sep
    x_separation[valid_indices] = x_sep

    if model_time_missing:
        diagnostics = {
            "grid_y_indices": y_indices,
            "grid_x_indices": x_indices,
            "grid_y_separation": y_separation,
            "grid_x_separation": x_separation,
            "model_sampling_times": model_sampling_times,
            "out_of_range_count": int(valid_indices.size),
            "model_time_missing": True,
        }
        return temperature_profile, dewpoint_profile, diagnostics

    for observation_index in valid_indices:
        target_time = observation_times[observation_index]
        if not model_time_missing and (
            target_time < model_times.min() or target_time > model_times.max()
        ):
            out_of_range_count += 1
            continue
        lower_time_index = np.searchsorted(model_times, target_time, side="right") - 1
        upper_time_index = lower_time_index + 1
        if lower_time_index < 0:
            lower_time_index = upper_time_index = 0
        elif upper_time_index >= model_times.size:
            lower_time_index = upper_time_index = model_times.size - 1

        y_index = y_indices[observation_index]
        x_index = x_indices[observation_index]
        lower_profile = _cube_vertical_profile(
            temperature_cube,
            lower_time_index,
            y_index,
            x_index,
        )
        upper_profile = _cube_vertical_profile(
            temperature_cube,
            upper_time_index,
            y_index,
            x_index,
        )
        if lower_time_index != upper_time_index:
            time_fraction = (target_time - model_times[lower_time_index]) / (
                model_times[upper_time_index] - model_times[lower_time_index]
            )
            time_fraction = float(np.clip(time_fraction, 0.0, 1.0))
        else:
            time_fraction = 0.0
        temperature_profile_level = lower_profile + time_fraction * (
            upper_profile - lower_profile
        )

        humidity_profile_level = _cube_vertical_profile(
            humidity_cube,
            lower_time_index,
            y_index,
            x_index,
        )
        humidity_profile_upper = _cube_vertical_profile(
            humidity_cube,
            upper_time_index,
            y_index,
            x_index,
        )
        humidity_profile_level = humidity_profile_level + time_fraction * (
            humidity_profile_upper - humidity_profile_level
        )
        if exner_cube is not None:
            exner_profile_level = _cube_vertical_profile(
                exner_cube,
                lower_time_index,
                y_index,
                x_index,
            )
            exner_profile_upper = _cube_vertical_profile(
                exner_cube,
                upper_time_index,
                y_index,
                x_index,
            )
            exner_profile_level = exner_profile_level + time_fraction * (
                exner_profile_upper - exner_profile_level
            )
        else:
            exner_profile_level = None

        has_explicit_pressure = temperature_cube.coords(
            "pressure"
        ) or temperature_cube.coords("air_pressure")
        if has_explicit_pressure:
            lower_pressure = _cube_model_profile_pressure(
                temperature_cube,
                None,
                y_index,
                x_index,
                lower_time_index,
            )
            upper_pressure = _cube_model_profile_pressure(
                temperature_cube,
                None,
                y_index,
                x_index,
                upper_time_index,
            )
            common_pressure_size = min(
                lower_pressure.size,
                upper_pressure.size,
            )
            model_pressure = lower_pressure[:common_pressure_size] + time_fraction * (
                upper_pressure[:common_pressure_size]
                - lower_pressure[:common_pressure_size]
            )
        elif exner_profile_level is not None:
            model_pressure = _cube_model_profile_pressure(
                temperature_cube,
                exner_profile_level,
                y_index,
                x_index,
                lower_time_index,
            )
        elif pressure_cube is not None:
            lower_pressure = _cube_vertical_profile(
                pressure_cube,
                lower_time_index,
                y_index,
                x_index,
            )
            upper_pressure = _cube_vertical_profile(
                pressure_cube,
                upper_time_index,
                y_index,
                x_index,
            )
            common_pressure_size = min(
                lower_pressure.size,
                upper_pressure.size,
            )
            model_pressure = lower_pressure[:common_pressure_size] + time_fraction * (
                upper_pressure[:common_pressure_size]
                - lower_pressure[:common_pressure_size]
            )
            if pressure_cube.units.is_convertible(
                "Pa"
            ) or pressure_cube.units.is_convertible("hPa"):
                model_pressure = pressure_cube.units.convert(
                    model_pressure,
                    "hPa",
                )
        else:
            lower_pressure = _cube_model_profile_pressure(
                temperature_cube,
                None,
                y_index,
                x_index,
                lower_time_index,
            )
            upper_pressure = _cube_model_profile_pressure(
                temperature_cube,
                None,
                y_index,
                x_index,
                upper_time_index,
            )
            common_pressure_size = min(
                lower_pressure.size,
                upper_pressure.size,
            )
            model_pressure = lower_pressure[:common_pressure_size] + time_fraction * (
                upper_pressure[:common_pressure_size]
                - lower_pressure[:common_pressure_size]
            )
        if (
            exner_profile_level is not None
            and temperature_cube.name() == "air_potential_temperature"
        ):
            temperature_profile_level = temperature_profile_level * exner_profile_level
            temperature_profile_level = temperature_profile_level - 273.15
        else:
            temperature_profile_level = temperature_cube.units.convert(
                temperature_profile_level,
                "degC",
            )

        temperature_c = _log_pressure_interpolate(
            model_pressure,
            temperature_profile_level,
            np.asarray([pressure[observation_index]]),
        )[0]
        dewpoint_c = np.nan
        if np.isfinite(temperature_c):
            humidity_c = _log_pressure_interpolate(
                model_pressure,
                humidity_profile_level,
                np.asarray([pressure[observation_index]]),
            )[0]
            if np.isfinite(humidity_c):
                dewpoint_c = _specific_humidity_dewpoint_celsius(
                    np.asarray([temperature_c]),
                    np.asarray([humidity_c]),
                    np.asarray([pressure[observation_index]]),
                )[0]

        temperature_profile[observation_index] = temperature_c
        dewpoint_profile[observation_index] = dewpoint_c
        model_sampling_times[observation_index] = model_times[
            lower_time_index
        ] + time_fraction * (
            model_times[upper_time_index] - model_times[lower_time_index]
        )

    diagnostics = {
        "grid_y_indices": y_indices,
        "grid_x_indices": x_indices,
        "grid_y_separation": y_separation,
        "grid_x_separation": x_separation,
        "model_sampling_times": model_sampling_times,
        "out_of_range_count": out_of_range_count,
        "model_time_missing": model_time_missing,
    }
    return temperature_profile, dewpoint_profile, diagnostics


def _specific_humidity_dewpoint_celsius(
    model_temperature,
    specific_humidity,
    pressure_hpa,
):
    """Derive dewpoint Celsius from temperature, specific humidity and pressure."""
    temperature_c = _temperature_to_celsius(model_temperature)
    humidity = np.asarray(specific_humidity, dtype=float).reshape(-1)
    pressure = np.asarray(pressure_hpa, dtype=float).reshape(-1)
    common_size = min(temperature_c.size, humidity.size, pressure.size)
    temperature_c = temperature_c[:common_size]
    humidity = humidity[:common_size]
    pressure = pressure[:common_size]

    epsilon = 0.622
    mixing_ratio = humidity / np.maximum(1.0 - humidity, 1e-8)
    vapour_pressure = pressure * mixing_ratio / (epsilon + mixing_ratio)

    dewpoint_c = np.full(common_size, np.nan, dtype=float)
    positive = temperature_c >= 0.0
    negative = ~positive
    with np.errstate(divide="ignore", invalid="ignore"):
        dewpoint_c[positive] = (
            243.5 * np.log(np.maximum(vapour_pressure[positive], 1e-8) / 6.112)
        ) / (17.67 - np.log(np.maximum(vapour_pressure[positive], 1e-8) / 6.112))
        dewpoint_c[negative] = (
            272.62 * np.log(np.maximum(vapour_pressure[negative], 1e-8) / 6.112)
        ) / (22.46 - np.log(np.maximum(vapour_pressure[negative], 1e-8) / 6.112))
    return dewpoint_c


def _pressure_to_hpa(cube_or_values):
    """Convert pressure-like values or cubes to hPa."""
    if isinstance(cube_or_values, (iris.cube.Cube, iris.cube.CubeList)):
        cube = _first_cube(cube_or_values)
        values = np.asarray(cube.data).squeeze().reshape(-1)
        units = cube.units
    else:
        values = np.asarray(cube_or_values, dtype=float).squeeze().reshape(-1)
        units = None

    if units is not None:
        try:
            if units.is_convertible("Pa") or units.is_convertible("hPa"):
                values = units.convert(values, "hPa")
        except (TypeError, ValueError):
            pass
    elif values.size and np.nanmax(np.abs(values)) > 2000.0:
        values = values / 100.0
    return np.asarray(values, dtype=float).reshape(-1)


def _model_dewpoint_celsius(model_temperature, model_relative_humidity):
    """Derive model dewpoint Celsius from temperature and relative humidity."""
    temperature_c = _temperature_to_celsius(model_temperature)
    humidity = np.asarray(model_relative_humidity, dtype=float).reshape(-1)
    humidity = np.asarray(humidity, dtype=float)
    if humidity.size == 0:
        return humidity

    if np.nanmax(humidity) <= 1.2:
        humidity = humidity * 100.0

    humidity = np.clip(humidity, 0.01, 100.0)
    vapor_pressure_water = 6.112 * np.exp(
        (17.67 * temperature_c) / (temperature_c + 243.5)
    )
    vapor_pressure_ice = 6.112 * np.exp(
        (22.46 * temperature_c) / (temperature_c + 272.62)
    )
    saturation_vapour_pressure = np.where(
        temperature_c < 0.0,
        vapor_pressure_ice,
        vapor_pressure_water,
    )
    vapour_pressure = saturation_vapour_pressure * humidity / 100.0
    dewpoint_c = np.full_like(temperature_c, np.nan, dtype=float)
    positive = temperature_c >= 0.0
    negative = ~positive

    with np.errstate(divide="ignore", invalid="ignore"):
        dewpoint_c[positive] = (243.5 * np.log(vapour_pressure[positive] / 6.112)) / (
            17.67 - np.log(vapour_pressure[positive] / 6.112)
        )
        dewpoint_c[negative] = (272.62 * np.log(vapour_pressure[negative] / 6.112)) / (
            22.46 - np.log(vapour_pressure[negative] / 6.112)
        )
    return dewpoint_c


def _profile_pair(pressure, values):
    """Combine pressure and profile values, remove non-finite pairs and sort."""
    pressure = np.asarray(pressure, dtype=float).reshape(-1)
    values = np.asarray(values, dtype=float).reshape(-1)
    if pressure.size != values.size:
        if pressure.size == 1:
            pressure = np.repeat(pressure, values.size)
        elif values.size == 1:
            values = np.repeat(values, pressure.size)
        else:
            common_size = min(pressure.size, values.size)
            pressure = pressure[:common_size]
            values = values[:common_size]

    valid = np.isfinite(pressure) & np.isfinite(values)
    pressure = pressure[valid]
    values = values[valid]
    if pressure.size == 0:
        return np.empty((0, 2), dtype=float)

    order = np.argsort(pressure)[::-1]
    return np.column_stack((pressure[order], values[order]))


def _trajectory_values(values):
    """Return finite one-dimensional trajectory values."""
    if values is None:
        return np.empty(0, dtype=float)
    if isinstance(values, (iris.cube.Cube, iris.cube.CubeList)):
        values = _first_cube(values)
        values = np.asarray(values.data).squeeze().reshape(-1)
    else:
        values = np.asarray(values).squeeze().reshape(-1)
    try:
        numeric = np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        return np.empty(0, dtype=float)
    return numeric[np.isfinite(numeric)]


def plot_radiosonde_trajectory(
    obs_azimuth,
    obs_range,
    obs_pressure=None,
    filename=None,
    title="Observed radiosonde displacement",
):
    """Plot a radiosonde launch-relative polar trajectory."""
    azimuth = _trajectory_values(obs_azimuth)
    trajectory_range = _trajectory_values(obs_range)
    pressure = _trajectory_values(obs_pressure)
    common_size = min(
        azimuth.size,
        trajectory_range.size,
        pressure.size if pressure.size else trajectory_range.size,
    )
    if common_size == 0:
        raise ValueError("Radiosonde azimuth/range data are unavailable")

    azimuth = azimuth[:common_size]
    trajectory_range = trajectory_range[:common_size]
    if pressure.size:
        pressure = pressure[:common_size]
    else:
        pressure = np.full(common_size, np.nan)

    figure = plt.figure(figsize=(7, 7), dpi=100)
    axis = figure.add_subplot(1, 1, 1, projection="polar")
    theta = np.deg2rad(azimuth)
    pressure_bands = [
        ("850 hPa to surface", 850.0, np.inf, "green"),
        ("550–850 hPa", 550.0, 850.0, "royalblue"),
        ("350–550 hPa", 350.0, 550.0, "orange"),
        ("200–350 hPa", 200.0, 350.0, "orangered"),
        ("below 200 hPa", -np.inf, 200.0, "purple"),
    ]
    for label, lower_pressure, upper_pressure, color in pressure_bands:
        in_band = (
            np.isfinite(pressure)
            & (pressure >= lower_pressure)
            & (pressure < upper_pressure)
        )
        axis.plot(
            theta[in_band],
            trajectory_range[in_band],
            color=color,
            linewidth=2.0,
            label=label,
        )
    if np.isfinite(pressure).any():
        axis.legend(loc="lower left", fontsize="small")
    axis.set_theta_zero_location("N")
    axis.set_theta_direction(-1)
    axis.set_rlabel_position(90)
    axis.yaxis.set_major_formatter(FuncFormatter(lambda r, pos: f"{r:g}\n km"))
    axis.set_title(title)
    axis.grid(True)

    if filename is None:
        filename = "radiosonde_trajectory.png"
    figure.savefig(filename, dpi=150)
    plt.close(figure)
    return filename


def plot_tephigram(
    obs_pressure,
    obs_temperature,
    obs_dewpoint,
    model_pressure=None,
    model_exner=None,
    model_temperature=None,
    model_dewpoint=None,
    model_relative_humidity=None,
    model_specific_humidity=None,
    obs_latitude=None,
    obs_longitude=None,
    obs_azimuth=None,
    obs_range=None,
    latitude=None,
    longitude=None,
    filename=None,
    trajectory_following=False,
    **kwargs,
):
    """Plot observed and model temperature/dewpoint profiles on a tephigram."""
    try:
        import tephi
    except ImportError as err:
        raise ImportError(
            "The 'tephi' package is required; install it with 'pip install tephi'"
        ) from err

    launch_datetime = None
    if isinstance(obs_pressure, (iris.cube.Cube, iris.cube.CubeList)):
        obs_pressure_cube = _first_cube(obs_pressure)
        launch_datetime = _cube_launch_datetime(obs_pressure_cube)

    launch_latitude, launch_longitude = _launch_position(
        obs_latitude, obs_longitude, obs_pressure
    )
    if launch_latitude is not None:
        latitude = launch_latitude
    if launch_longitude is not None:
        longitude = launch_longitude

    obs_p = _pressure_to_hpa(obs_pressure)
    obs_t = _temperature_to_celsius(obs_temperature)
    obs_td = _temperature_to_celsius(obs_dewpoint)

    trajectory_model_profile = None

    model_temp_cube = None
    model_rh_cube = None
    model_q_cube = None
    model_pressure_cube = None
    model_exner_cube = None
    if isinstance(model_temperature, (iris.cube.Cube, iris.cube.CubeList)):
        model_temp_cube = _first_cube(model_temperature)
    if isinstance(model_relative_humidity, (iris.cube.Cube, iris.cube.CubeList)):
        model_rh_cube = _first_cube(model_relative_humidity)
    if isinstance(model_specific_humidity, (iris.cube.Cube, iris.cube.CubeList)):
        model_q_cube = _first_cube(model_specific_humidity)
    if isinstance(model_pressure, (iris.cube.Cube, iris.cube.CubeList)):
        model_pressure_cube = _first_cube(model_pressure)
    if isinstance(model_exner, (iris.cube.Cube, iris.cube.CubeList)):
        model_exner_cube = _first_cube(model_exner)

    if trajectory_following:
        has_explicit_pressure = model_temp_cube is not None and (
            model_temp_cube.coords("pressure") or model_temp_cube.coords("air_pressure")
        )
        requires_exner = model_temp_cube is not None and (
            model_temp_cube.name() == "air_potential_temperature"
            or not has_explicit_pressure
        )
        if (
            obs_latitude is None
            or obs_longitude is None
            or model_temp_cube is None
            or model_q_cube is None
            or (
                model_exner_cube is None
                and model_pressure_cube is None
                and requires_exner
            )
        ):
            raise ValueError(
                "Trajectory-following collocation requires observed latitude, "
                "longitude, model potential temperature, Exner pressure and "
                "specific humidity"
            )
        obs_latitude_cube = _first_cube(obs_latitude)
        obs_longitude_cube = _first_cube(obs_longitude)
        latitude_values = np.asarray(
            obs_latitude_cube.data,
            dtype=float,
        ).reshape(-1)
        longitude_values = np.asarray(
            obs_longitude_cube.data,
            dtype=float,
        ).reshape(-1)
        trajectory_model_profile = collocate_model_trajectory(
            model_temp_cube,
            model_q_cube,
            model_exner_cube,
            model_pressure_cube,
            obs_p,
            latitude_values,
            longitude_values,
            obs_pressure_cube
            if isinstance(obs_pressure, (iris.cube.Cube, iris.cube.CubeList))
            else obs_pressure,
        )

    if (
        not trajectory_following
        and model_temp_cube is not None
        and latitude is not None
        and longitude is not None
    ):
        model_temp_cube = regrid_to_single_point(
            model_temp_cube,
            latitude,
            longitude,
            latlon_in_type="realworld",
            method="Nearest",
            boundary_margin=0,
        )
    if (
        not trajectory_following
        and model_rh_cube is not None
        and latitude is not None
        and longitude is not None
    ):
        model_rh_cube = regrid_to_single_point(
            model_rh_cube,
            latitude,
            longitude,
            latlon_in_type="realworld",
            method="Nearest",
            boundary_margin=0,
        )
    if (
        not trajectory_following
        and model_q_cube is not None
        and latitude is not None
        and longitude is not None
    ):
        model_q_cube = regrid_to_single_point(
            model_q_cube,
            latitude,
            longitude,
            latlon_in_type="realworld",
            method="Nearest",
            boundary_margin=0,
        )
    if (
        not trajectory_following
        and model_pressure_cube is not None
        and model_exner_cube is None
        and latitude is not None
        and longitude is not None
    ):
        model_pressure_cube = regrid_to_single_point(
            model_pressure_cube,
            latitude,
            longitude,
            latlon_in_type="realworld",
            method="Nearest",
            boundary_margin=0,
        )
    if (
        not trajectory_following
        and model_exner_cube is not None
        and latitude is not None
        and longitude is not None
    ):
        model_exner_cube = regrid_to_single_point(
            model_exner_cube,
            latitude,
            longitude,
            latlon_in_type="realworld",
            method="Nearest",
            boundary_margin=0,
        )

    if trajectory_model_profile is not None:
        trajectory_temperature, trajectory_dewpoint, trajectory_diagnostics = (
            trajectory_model_profile
        )
        logger.info(
            "Trajectory model collocation: %d/%d valid samples, %d "
            "outside model time range, %d horizontal grid points; "
            "mean separation lon=%s lat=%s",
            np.isfinite(trajectory_temperature).sum(),
            trajectory_temperature.size,
            trajectory_diagnostics["out_of_range_count"],
            len(
                {
                    (y_index, x_index)
                    for y_index, x_index in zip(
                        trajectory_diagnostics["grid_y_indices"],
                        trajectory_diagnostics["grid_x_indices"],
                        strict=True,
                    )
                    if y_index >= 0 and x_index >= 0
                }
            ),
            np.nanmean(trajectory_diagnostics["grid_x_separation"]),
            np.nanmean(trajectory_diagnostics["grid_y_separation"]),
        )
        model_p = obs_p
        model_t = trajectory_temperature
        model_td = trajectory_dewpoint
    else:
        if model_temp_cube is not None and model_temp_cube.coords("pressure"):
            pressure_coord = model_temp_cube.coord("pressure")
            model_p = np.asarray(pressure_coord.points).reshape(-1)
            try:
                if pressure_coord.units.is_convertible("Pa"):
                    model_p = pressure_coord.units.convert(model_p, "hPa")
            except (TypeError, ValueError):
                pass
        elif model_exner_cube is not None:
            model_exner_cube = _nearest_time_slice(model_exner_cube, launch_datetime)
            model_p = _exner_to_pressure_hpa(
                np.asarray(model_exner_cube.data).squeeze()
            )
        elif model_pressure_cube is not None:
            model_p = _pressure_profile(model_pressure_cube, launch_datetime)
        elif model_pressure is not None:
            model_p = _pressure_profile(model_pressure, launch_datetime)
        else:
            model_p = np.asarray([], dtype=float)

        if model_temp_cube is not None:
            model_temp_cube = _nearest_time_slice(
                model_temp_cube,
                launch_datetime,
            )
            if (
                model_temp_cube.name() == "air_potential_temperature"
                and model_exner_cube is not None
            ):
                model_exner_cube = _nearest_time_slice(
                    model_exner_cube, launch_datetime
                )
                model_t = _potential_temperature_to_celsius(
                    model_temp_cube,
                    np.asarray(model_exner_cube.data).squeeze(),
                )
            else:
                model_t = _temperature_to_celsius(model_temp_cube)
        else:
            model_t = _temperature_to_celsius(model_temperature)

        if model_dewpoint is not None:
            model_td = _temperature_to_celsius(model_dewpoint)
        elif model_q_cube is not None:
            model_q_cube = _nearest_time_slice(model_q_cube, launch_datetime)
            model_td = _specific_humidity_dewpoint_celsius(
                model_t,
                np.asarray(model_q_cube.data).squeeze(),
                model_p,
            )
        elif model_rh_cube is not None:
            model_rh = _profile_values(model_rh_cube, launch_datetime)
            model_td = _model_dewpoint_celsius(model_temp_cube, model_rh)
        else:
            model_td = np.asarray([], dtype=float)

        common_profile_size = min(
            model_p.size,
            model_t.size,
            model_td.size if model_td.size else model_t.size,
        )
        model_p = model_p[:common_profile_size]
        model_t = model_t[:common_profile_size]
        if model_td.size:
            model_td = model_td[:common_profile_size]
        if model_p.size != model_t.size and model_p.size == 1:
            model_p = np.repeat(model_p, model_t.size)

        tropospheric = (
            np.isfinite(model_p)
            & np.isfinite(model_t)
            & (model_p >= 100.0)
            & (model_p <= 1050.0)
        )
        model_p = model_p[tropospheric]
        model_t = model_t[tropospheric]
        if model_td.size:
            model_td = model_td[:common_profile_size][tropospheric]

    obs_temp_profile = _profile_pair(obs_p, obs_t)
    obs_dew_profile = _profile_pair(obs_p, obs_td)
    model_temp_profile = _profile_pair(model_p, model_t)
    model_dew_profile = _profile_pair(model_p, model_td)

    figure = plt.figure(figsize=(7, 7), dpi=100)
    tephigram = tephi.TephiAxes()
    #  (1, 1, 1),
    #  figure=figure,
    #  isotherm_locator=20,
    #  dry_adiabat_locator=20,
    # )
    tephigram.add_isobars(text={"alpha": 0.0})
    tephigram.add_wet_adiabats()
    tephigram.add_mixing_ratios()
    tephigram.plot(
        obs_temp_profile,
        label="Observed temperature",
        linewidth=2.0,
        linestyle="-",
        color="red",
    )
    tephigram.plot(
        obs_dew_profile,
        label="Observed dewpoint",
        linewidth=2.0,
        linestyle="-",
        color="blue",
    )
    if model_temp_profile.size:
        model_temperature_label = (
            "Trajectory-following model temperature"
            if trajectory_following
            else "Model temperature"
        )
        tephigram.plot(
            model_temp_profile,
            label=model_temperature_label,
            linewidth=1.5,
            linestyle="--",
            color="red",
        )
    if model_dew_profile.size:
        model_dewpoint_label = (
            "Trajectory-following model dewpoint"
            if trajectory_following
            else "Model dewpoint"
        )
        tephigram.plot(
            model_dew_profile,
            label=model_dewpoint_label,
            linewidth=1.5,
            linestyle="--",
            color="blue",
        )

    title = get_recipe_metadata().get("title", "")
    if launch_datetime is not None:
        title = f"{title}\nLaunch: {launch_datetime}"
    tephigram.figure.suptitle(title)

    if filename is None:
        filename = f"{slugify(title)}.png"
    figure.savefig(filename, dpi=100)

    if obs_azimuth is not None and obs_range is not None:
        trajectory_filename = str(filename).replace(".png", "_trajectory.png")
        plot_radiosonde_trajectory(
            obs_azimuth,
            obs_range,
            obs_pressure=obs_p,
            filename=trajectory_filename,
            title="",
        )
    plt.close(figure)

    if isinstance(obs_pressure, (iris.cube.Cube, iris.cube.CubeList)):
        return obs_pressure
    return obs_pressure
