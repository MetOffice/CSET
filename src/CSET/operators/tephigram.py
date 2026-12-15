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
from pathlib import Path

import iris
import iris.cube
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter

from CSET._common import get_recipe_metadata, slugify
from CSET.operators._utils import get_cube_yxcoordname

logger = logging.getLogger(__name__)

PRESSURE_BANDS = (
    ("850 hPa to surface", 850.0, np.inf, "green"),
    ("550–850 hPa", 550.0, 850.0, "orange"),
    ("350–550 hPa", 350.0, 550.0, "royalblue"),
    ("200–350 hPa", 200.0, 350.0, "orangered"),
    ("below 200 hPa", -np.inf, 200.0, "purple"),
)


def _float_values(values):
    """Return numeric values with masked entries represented as NaN."""
    masked_values = np.ma.asarray(values, dtype=float)
    return np.asarray(masked_values.filled(np.nan), dtype=float)


def _first_cube(cubes):
    """Return the first cube from a cube or CubeList."""
    if isinstance(cubes, iris.cube.Cube):
        return cubes
    if isinstance(cubes, iris.cube.CubeList) and cubes:
        return cubes[0]
    raise ValueError("A tephigram profile cube is missing")


def _model_cube(cubes, *, model_name=None, optional=False):
    """Select the spatial model cube from a mixed observation/model CubeList."""
    if isinstance(cubes, iris.cube.Cube):
        cube_model_name = cubes.attributes.get("model_name")
        if (
            model_name is not None
            and cube_model_name is not None
            and cube_model_name != model_name
        ):
            if optional:
                return None
            raise ValueError(f"No model cube matched model name {model_name!r}")
        return cubes
    if not isinstance(cubes, iris.cube.CubeList) or not cubes:
        if optional:
            return None
        raise ValueError("A tephigram model cube is missing")

    named_cubes = [cube for cube in cubes if "model_name" in cube.attributes]
    if model_name is not None and named_cubes:
        cubes = iris.cube.CubeList(
            cube for cube in named_cubes if cube.attributes["model_name"] == model_name
        )
        if not cubes:
            if optional:
                return None
            raise ValueError(f"No model cube matched model name {model_name!r}")

    spatial_cubes = []
    non_spatial_cubes = []
    for cube in cubes:
        try:
            y_coord, x_coord = get_cube_yxcoordname(cube)
        except ValueError:
            non_spatial_cubes.append(cube)
            continue
        y_dims = cube.coord_dims(y_coord)
        x_dims = cube.coord_dims(x_coord)
        if not y_dims or not x_dims:
            non_spatial_cubes.append(cube)
            continue
        is_observation_track = (
            y_dims == x_dims
            and cube.coord(y_coord).ndim == 1
            and cube.coord(x_coord).ndim == 1
        )
        if is_observation_track:
            continue
        else:
            spatial_cubes.append(cube)
    if len(spatial_cubes) == 1:
        return spatial_cubes[0]
    if len(spatial_cubes) > 1:
        temperature_cubes = [
            cube
            for cube in spatial_cubes
            if cube.name() == "temperature_at_pressure_levels"
        ]
        if len(temperature_cubes) == 1:
            return temperature_cubes[0]

        potential_temperature_cubes = [
            cube for cube in spatial_cubes if cube.name() == "air_potential_temperature"
        ]
        if len(potential_temperature_cubes) == 1:
            return potential_temperature_cubes[0]

        raise ValueError("More than one spatial model cube matched the tephigram")
    if len(non_spatial_cubes) == 1:
        return non_spatial_cubes[0]
    if optional:
        return None
    return cubes[0]


def _selected_model_cube(value, model_name, *, optional=True):
    """Select a matching model cube when an operator input supplied cubes."""
    if not isinstance(value, (iris.cube.Cube, iris.cube.CubeList)) or not value:
        return None
    return _model_cube(value, model_name=model_name, optional=optional)


def _observation_cube(cubes):
    """Select a radiosonde profile from a mixed observation/model CubeList."""
    if isinstance(cubes, iris.cube.Cube):
        return cubes
    if not isinstance(cubes, iris.cube.CubeList) or not cubes:
        raise ValueError("A tephigram observation cube is missing")
    for cube in cubes:
        try:
            y_coord, x_coord = get_cube_yxcoordname(cube)
        except ValueError:
            return cube
        if (
            cube.coord_dims(y_coord)
            and cube.coord_dims(y_coord) == cube.coord_dims(x_coord)
            and cube.coord(y_coord).ndim == 1
            and cube.coord(x_coord).ndim == 1
        ):
            return cube
    return cubes[0]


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
    if time_coord.ndim == 0 or time_coord.shape[0] == 1:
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
            year, month, day, hour, minute, second = parts
            microsecond = getattr(value, "microsecond", 0)
            calendar_seconds = (
                ((year * 13 + month) * 32 + day) * 86400
                + hour * 3600
                + minute * 60
                + second
                + microsecond / 1_000_000
            )
            return calendar_seconds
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
        latitude_values = _float_values(latitude_cube.data).squeeze().reshape(-1)
        latitude_values = latitude_values[np.isfinite(latitude_values)]
        if latitude_values.size:
            latitude = float(latitude_values[0]) if latitude is None else latitude

    if isinstance(obs_longitude, (iris.cube.Cube, iris.cube.CubeList)):
        longitude_cube = _first_cube(obs_longitude)
        longitude_values = _float_values(longitude_cube.data).squeeze().reshape(-1)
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
        if not cube.coords("time"):
            raise ValueError("Observation time coordinate is missing")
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


def _trajectory_observation_time(obs_time, *observation_inputs):
    """Return an explicit or time-bearing observation input for trajectory sampling."""
    if obs_time is not None:
        return obs_time

    for values in observation_inputs:
        if isinstance(values, iris.cube.Cube):
            if values.coords("time"):
                return values
        elif isinstance(values, iris.cube.CubeList):
            for cube in values:
                if cube.coords("time"):
                    return cube

    raise ValueError(
        "Trajectory-following collocation requires observation time "
        "for array or time-less observation inputs"
    )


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


def _circular_longitude_distance(longitude_values, longitude):
    """Return the shortest grid-independent absolute distance to a longitude."""
    differences = (
        np.mod(
            np.asarray(longitude_values, dtype=float) - longitude + 180.0,
            360.0,
        )
        - 180.0
    )
    return np.abs(differences)


def _nearest_grid_indices(cube, latitudes, longitudes):
    """Return changing nearest horizontal grid indices for real-world positions."""
    y_coord, x_coord = get_cube_yxcoordname(cube)
    y_points = np.asarray(cube.coord(y_coord).points, dtype=float)
    x_points = np.asarray(cube.coord(x_coord).points, dtype=float)
    if y_points.ndim != 1 or x_points.ndim != 1:
        raise ValueError("Nearest gridpoint selection requires 1D coordinates")
    y_values = y_points.reshape(-1)
    x_values = x_points.reshape(-1)
    if not y_values.size or not x_values.size:
        raise ValueError("Nearest gridpoint selection requires non-empty coordinates")
    if not np.all(np.isfinite(y_values)) or not np.all(np.isfinite(x_values)):
        raise ValueError("Nearest gridpoint selection requires finite coordinates")
    coord_system = cube.coord(x_coord).coord_system

    if isinstance(coord_system, iris.coord_systems.RotatedGeogCS):
        import cartopy.crs as ccrs

        rotated_points = coord_system.as_cartopy_crs().transform_points(
            ccrs.Geodetic(),
            longitudes,
            latitudes,
        )
        latitude_values = rotated_points[:, 1]
        longitude_values = rotated_points[:, 0]
        if np.max(x_values) > 180.0:
            x_values = np.mod(x_values + 180.0, 360.0) - 180.0
            longitude_values = (
                np.mod(
                    longitude_values + 180.0,
                    360.0,
                )
                - 180.0
            )
    else:
        latitude_values = latitudes
        if np.nanmin(x_values) < 0.0:
            x_values = np.mod(x_values + 180.0, 360.0) - 180.0
            longitude_values = (
                np.mod(
                    np.asarray(longitudes, dtype=float) + 180.0,
                    360.0,
                )
                - 180.0
            )
        elif np.nanmax(x_values) > 180.0:
            x_values = np.mod(x_values, 360.0)
            longitude_values = np.mod(np.asarray(longitudes, dtype=float), 360.0)
        else:
            x_values = np.mod(x_values + 180.0, 360.0) - 180.0
            longitude_values = (
                np.mod(
                    np.asarray(longitudes, dtype=float) + 180.0,
                    360.0,
                )
                - 180.0
            )

    y_indices = np.asarray(
        [int(np.argmin(np.abs(y_values - latitude))) for latitude in latitude_values],
        dtype=int,
    )
    x_indices = np.asarray(
        [
            int(np.argmin(_circular_longitude_distance(x_values, longitude)))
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
            float(
                _circular_longitude_distance(
                    np.asarray([x_values[x_index]]),
                    longitude,
                )[0]
            )
            for x_index, longitude in zip(x_indices, longitude_values, strict=True)
        ]
    )
    return y_indices, x_indices, y_separation, x_separation


def _cube_vertical_profile(cube, time_index, y_index, x_index):
    """Extract one vertical profile from a model cube without fixed axis assumptions."""
    index = [slice(None)] * cube.ndim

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

    return _float_values(cube[tuple(index)].data).reshape(-1)


def _nearest_grid_point_cube(cube, latitude, longitude, launch_datetime):
    """Slice a model cube to its launch-time nearest grid point while still lazy."""
    if cube is None:
        return None

    cube = _nearest_time_slice(cube, launch_datetime)
    if latitude is None or longitude is None:
        return cube

    try:
        y_coord, x_coord = get_cube_yxcoordname(cube)
    except ValueError:
        return cube

    y_indices, x_indices, _, _ = _nearest_grid_indices(
        cube,
        np.asarray([latitude], dtype=float),
        np.asarray([longitude], dtype=float),
    )
    y_dims = cube.coord_dims(y_coord)
    x_dims = cube.coord_dims(x_coord)
    if len(y_dims) != 1 or len(x_dims) != 1:
        raise ValueError("Nearest model gridpoint selection requires 1D coordinates")

    index = [slice(None)] * cube.ndim
    index[y_dims[0]] = int(y_indices[0])
    index[x_dims[0]] = int(x_indices[0])
    return cube[tuple(index)]


def _align_model_profile_levels(profile, source_cube, target_cube):
    """Align a model profile to target levels using native vertical coordinates."""
    if source_cube is None or target_cube is None:
        return profile
    profile = np.asarray(profile, dtype=float).reshape(-1)
    for coord_name in ("level_height", "model_level_number", "sigma"):
        if not source_cube.coords(coord_name) or not target_cube.coords(coord_name):
            continue
        source_coord = source_cube.coord(coord_name)
        target_coord = target_cube.coord(coord_name)
        if not source_cube.coord_dims(source_coord) or not target_cube.coord_dims(
            target_coord
        ):
            continue
        source_points = np.asarray(source_coord.points, dtype=float).reshape(-1)
        target_points = np.asarray(target_coord.points, dtype=float).reshape(-1)
        if source_points.size != profile.size:
            continue
        indices = [
            int(np.argmin(np.abs(source_points - point))) for point in target_points
        ]
        return profile[indices]
    if target_cube.coords("model_level_number"):
        target_dim = target_cube.coord_dims("model_level_number")[0]
        return profile[: min(profile.size, target_cube.shape[target_dim])]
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
            values = _float_values(cube.data).squeeze()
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
    values = _float_values(cube.data).squeeze()
    return values.reshape(-1)


def _wind_values_and_units(values, launch_datetime=None, observed=False):
    """Return one wind profile and its units, keeping all observed levels."""
    if isinstance(values, (iris.cube.Cube, iris.cube.CubeList)):
        if isinstance(values, iris.cube.CubeList) and not values:
            return np.empty(0, dtype=float), None
        cube = _observation_cube(values) if observed else _model_cube(values)
        if not observed:
            cube = _nearest_time_slice(cube, launch_datetime)
        profile = _float_values(cube.data).squeeze().reshape(-1)
        return profile, cube.units
    if values is None:
        return np.empty(0, dtype=float), None
    return np.asarray(values, dtype=float).squeeze().reshape(-1), None


def _selected_model_input(selected, supplied):
    """Return a matched model cube, without falling back to an observation cube."""
    if isinstance(supplied, (iris.cube.Cube, iris.cube.CubeList)):
        return selected
    return supplied


def _convert_wind_units(values, units, target_units, *, unitless_scale=1.0):
    """Convert wind values with unitless input following the source m/s convention."""
    values = np.asarray(values, dtype=float)
    if units is None:
        return values * unitless_scale
    try:
        if units.is_convertible(target_units):
            return np.asarray(units.convert(values, target_units), dtype=float)
    except (AttributeError, TypeError, ValueError):
        pass
    unit_text = str(units).lower().replace(" ", "")
    knots_per_metre_per_second = 1.9438444924406
    if target_units == "knots":
        if unit_text in {"kt", "knot", "knots"}:
            return values
        try:
            if units.is_convertible("m s-1"):
                return (
                    np.asarray(units.convert(values, "m s-1"), dtype=float)
                    * knots_per_metre_per_second
                )
        except (AttributeError, TypeError, ValueError):
            pass
        if unit_text in {"m/s", "ms-1", "m.s-1"}:
            return values * knots_per_metre_per_second
    if target_units == "m s-1" and unit_text in {"kt", "knot", "knots"}:
        return values / knots_per_metre_per_second
    if target_units == "degrees" and unit_text in {"degree", "degrees", "deg"}:
        return values
    if target_units == "m s-1" and unit_text in {"m/s", "ms-1", "m.s-1"}:
        return values
    raise ValueError(f"Wind units {units!s} are not convertible to {target_units}")


def _temperature_to_celsius(cube_or_values):
    """Convert temperature-like values or cubes to Celsius."""
    if isinstance(cube_or_values, (iris.cube.Cube, iris.cube.CubeList)):
        cube = _first_cube(cube_or_values)
        values = _float_values(cube.data).squeeze().reshape(-1)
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
        theta = _float_values(cube.data).squeeze().reshape(-1)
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


def _time_interpolate(lower, upper, fraction):
    """Interpolate profiles in time without copying an unchanged profile."""
    if fraction == 0.0 or lower is upper:
        return lower
    return lower + fraction * (upper - lower)


def _time_bracket(times, target):
    """Return bracketing model-time indices and interpolation fraction."""
    if times.size == 1:
        return 0, 0, 0.0
    if target <= times[0]:
        return 0, 0, 0.0
    if target >= times[-1]:
        last = times.size - 1
        return last, last, 0.0
    lower = int(
        np.clip(np.searchsorted(times, target, side="right") - 1, 0, times.size - 1)
    )
    upper = min(lower + 1, times.size - 1)
    if lower == upper:
        return lower, upper, 0.0
    fraction = (target - times[lower]) / (times[upper] - times[lower])
    return lower, upper, float(np.clip(fraction, 0.0, 1.0))


def collocate_model_trajectory(
    temperature_cube,
    humidity_cube,
    exner_cube,
    pressure_cube,
    obs_pressure,
    obs_latitude,
    obs_longitude,
    obs_time,
    wind_speed_cube=None,
    wind_direction_cube=None,
    eastward_wind_cube=None,
    northward_wind_cube=None,
    relative_humidity_cube=None,
):
    """Collocate model temperature/dewpoint along an observed radiosonde trajectory."""
    temperature_cube = _first_cube(temperature_cube)
    humidity_cube = _first_cube(humidity_cube) if humidity_cube is not None else None
    relative_humidity_cube = (
        _first_cube(relative_humidity_cube)
        if relative_humidity_cube is not None
        else None
    )
    exner_cube = _first_cube(exner_cube) if exner_cube is not None else None
    pressure_cube = _first_cube(pressure_cube) if pressure_cube is not None else None
    wind_speed_cube = (
        _first_cube(wind_speed_cube) if wind_speed_cube is not None else None
    )
    wind_direction_cube = (
        _first_cube(wind_direction_cube) if wind_direction_cube is not None else None
    )
    eastward_wind_cube = (
        _first_cube(eastward_wind_cube) if eastward_wind_cube is not None else None
    )
    northward_wind_cube = (
        _first_cube(northward_wind_cube) if northward_wind_cube is not None else None
    )
    has_vector_winds = (
        eastward_wind_cube is not None and northward_wind_cube is not None
    )
    has_speed_direction = (
        wind_speed_cube is not None and wind_direction_cube is not None
    )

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
    if model_times.size < 1:
        raise ValueError("Model time coordinates are unavailable")
    fixed_model_time = model_times.size == 1

    out_of_range_count = 0
    clamped_time_count = 0

    temperature_profile = np.full(common_size, np.nan, dtype=float)
    dewpoint_profile = np.full(common_size, np.nan, dtype=float)
    wind_eastward_profile = np.full(common_size, np.nan, dtype=float)
    wind_northward_profile = np.full(common_size, np.nan, dtype=float)
    model_sampling_times = np.full(common_size, np.nan, dtype=float)
    y_indices = np.full(common_size, -1, dtype=int)
    x_indices = np.full(common_size, -1, dtype=int)
    y_separation = np.full(common_size, np.nan, dtype=float)
    x_separation = np.full(common_size, np.nan, dtype=float)
    if exner_cube is not None and exner_cube.coords("model_level_number"):
        pressure_level_cube = exner_cube
    elif pressure_cube is not None and pressure_cube.coords("model_level_number"):
        pressure_level_cube = pressure_cube
    elif temperature_cube.coords("model_level_number"):
        pressure_level_cube = temperature_cube
    else:
        pressure_level_cube = None
    model_level_numbers = (
        np.asarray(
            pressure_level_cube.coord("model_level_number").points, dtype=int
        ).reshape(-1)
        if pressure_level_cube is not None
        else np.empty(0, dtype=int)
    )
    model_level_pressures = np.full(
        (common_size, model_level_numbers.size), np.nan, dtype=float
    )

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

    wind_grid_indices = {}
    for name, cube in (
        ("wind_speed", wind_speed_cube),
        ("wind_direction", wind_direction_cube),
        ("eastward_wind", eastward_wind_cube),
        ("northward_wind", northward_wind_cube),
    ):
        if cube is None:
            continue
        wind_times = _cube_time_seconds(cube)
        if model_time_missing != (wind_times is None) or (
            wind_times is not None
            and (
                wind_times.shape != model_times.shape
                or not np.allclose(wind_times, model_times, rtol=0.0, atol=1e-6)
            )
        ):
            raise ValueError(
                f"Model {name.replace('_', ' ')} time coordinates do not match "
                "the thermodynamic profile"
            )
        wind_y, wind_x, _, _ = _nearest_grid_indices(
            cube, latitudes[valid], longitudes[valid]
        )
        wind_y_indices = np.full(common_size, -1, dtype=int)
        wind_x_indices = np.full(common_size, -1, dtype=int)
        wind_y_indices[valid_indices] = wind_y
        wind_x_indices[valid_indices] = wind_x
        wind_grid_indices[name] = (wind_y_indices, wind_x_indices)

    profile_cache = {
        "temperature": {},
        "humidity": {},
        "exner": {},
        "pressure": {},
        "wind_speed": {},
        "wind_direction": {},
        "eastward_wind": {},
        "northward_wind": {},
    }

    def cached_profile(name, cube, time_index, y_index, x_index, target_units=None):
        if cube is None:
            return None
        key = (time_index, y_index, x_index)
        if key not in profile_cache[name]:
            values = _cube_vertical_profile(
                cube,
                time_index,
                y_index,
                x_index,
            )
            if target_units is not None:
                values = _convert_wind_units(values, cube.units, target_units)
            profile_cache[name][key] = values
        return profile_cache[name][key]

    for observation_index in valid_indices:
        target_time = observation_times[observation_index]
        if not fixed_model_time and target_time > model_times.max():
            out_of_range_count += 1
            continue
        if not fixed_model_time and target_time < model_times.min():
            target_time = model_times.min()
            clamped_time_count += 1
        lower_time_index, upper_time_index, time_fraction = _time_bracket(
            model_times, target_time
        )

        y_index = y_indices[observation_index]
        x_index = x_indices[observation_index]
        wind_position = {
            name: (indices[0][observation_index], indices[1][observation_index])
            for name, indices in wind_grid_indices.items()
        }
        lower_profile = cached_profile(
            "temperature",
            temperature_cube,
            lower_time_index,
            y_index,
            x_index,
        )
        upper_profile = cached_profile(
            "temperature",
            temperature_cube,
            upper_time_index,
            y_index,
            x_index,
        )
        temperature_profile_level = _time_interpolate(
            lower_profile, upper_profile, time_fraction
        )

        humidity_source = (
            humidity_cube if humidity_cube is not None else relative_humidity_cube
        )
        humidity_profile_level = cached_profile(
            "humidity",
            humidity_source,
            lower_time_index,
            y_index,
            x_index,
        )
        humidity_profile_upper = cached_profile(
            "humidity",
            humidity_source,
            upper_time_index,
            y_index,
            x_index,
        )
        humidity_profile_level = _time_interpolate(
            humidity_profile_level, humidity_profile_upper, time_fraction
        )
        if exner_cube is not None:
            exner_profile_level = cached_profile(
                "exner",
                exner_cube,
                lower_time_index,
                y_index,
                x_index,
            )
            exner_profile_upper = cached_profile(
                "exner",
                exner_cube,
                upper_time_index,
                y_index,
                x_index,
            )
            exner_profile_level = _time_interpolate(
                exner_profile_level, exner_profile_upper, time_fraction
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
            model_pressure = _time_interpolate(
                lower_pressure[:common_pressure_size],
                upper_pressure[:common_pressure_size],
                time_fraction,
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
            lower_pressure = cached_profile(
                "pressure",
                pressure_cube,
                lower_time_index,
                y_index,
                x_index,
            )
            upper_pressure = cached_profile(
                "pressure",
                pressure_cube,
                upper_time_index,
                y_index,
                x_index,
            )
            common_pressure_size = min(
                lower_pressure.size,
                upper_pressure.size,
            )
            model_pressure = _time_interpolate(
                lower_pressure[:common_pressure_size],
                upper_pressure[:common_pressure_size],
                time_fraction,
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
            model_pressure = _time_interpolate(
                lower_pressure[:common_pressure_size],
                upper_pressure[:common_pressure_size],
                time_fraction,
            )
        pressure_size = min(model_pressure.size, model_level_numbers.size)
        if pressure_size:
            model_level_pressures[observation_index, :pressure_size] = model_pressure[
                :pressure_size
            ]
        if has_vector_winds or has_speed_direction:
            wind_profiles = []
            for time_index in (lower_time_index, upper_time_index):
                if has_vector_winds:
                    eastward_y, eastward_x = wind_position["eastward_wind"]
                    northward_y, northward_x = wind_position["northward_wind"]
                    eastward = cached_profile(
                        "eastward_wind",
                        eastward_wind_cube,
                        time_index,
                        eastward_y,
                        eastward_x,
                        "m s-1",
                    )
                    northward = cached_profile(
                        "northward_wind",
                        northward_wind_cube,
                        time_index,
                        northward_y,
                        northward_x,
                        "m s-1",
                    )
                else:
                    speed_y, speed_x = wind_position["wind_speed"]
                    direction_y, direction_x = wind_position["wind_direction"]
                    speed = cached_profile(
                        "wind_speed",
                        wind_speed_cube,
                        time_index,
                        speed_y,
                        speed_x,
                        "m s-1",
                    )
                    direction = cached_profile(
                        "wind_direction",
                        wind_direction_cube,
                        time_index,
                        direction_y,
                        direction_x,
                        "degrees",
                    )
                    eastward, northward = _components_from_speed_direction(
                        speed, direction
                    )
                wind_profiles.append((eastward, northward))

            lower_wind, upper_wind = wind_profiles
            wind_pressure_cube = (
                eastward_wind_cube if has_vector_winds else wind_speed_cube
            )
            wind_position_name = "eastward_wind" if has_vector_winds else "wind_speed"
            wind_y, wind_x = wind_position[wind_position_name]
            if wind_pressure_cube.coords("pressure") or wind_pressure_cube.coords(
                "air_pressure"
            ):
                lower_wind_pressure = _cube_model_profile_pressure(
                    wind_pressure_cube,
                    None,
                    wind_y,
                    wind_x,
                    lower_time_index,
                )
                upper_wind_pressure = _cube_model_profile_pressure(
                    wind_pressure_cube,
                    None,
                    wind_y,
                    wind_x,
                    upper_time_index,
                )
                pressure_size = min(lower_wind_pressure.size, upper_wind_pressure.size)
                wind_model_pressure = _time_interpolate(
                    lower_wind_pressure[:pressure_size],
                    upper_wind_pressure[:pressure_size],
                    time_fraction,
                )
            else:
                pressure_source_cube = exner_cube
                if pressure_source_cube is None:
                    pressure_source_cube = pressure_cube
                if pressure_source_cube is None:
                    pressure_source_cube = temperature_cube
                wind_model_pressure = _align_model_profile_levels(
                    model_pressure, pressure_source_cube, wind_pressure_cube
                )
            wind_size = min(
                wind_model_pressure.size,
                lower_wind[0].size,
                lower_wind[1].size,
                upper_wind[0].size,
                upper_wind[1].size,
            )
            eastward = _time_interpolate(
                lower_wind[0][:wind_size],
                upper_wind[0][:wind_size],
                time_fraction,
            )
            northward = _time_interpolate(
                lower_wind[1][:wind_size],
                upper_wind[1][:wind_size],
                time_fraction,
            )
            target_pressure = np.asarray([pressure[observation_index]])
            wind_eastward_profile[observation_index] = _log_pressure_interpolate(
                wind_model_pressure[:wind_size], eastward, target_pressure
            )[0]
            wind_northward_profile[observation_index] = _log_pressure_interpolate(
                wind_model_pressure[:wind_size], northward, target_pressure
            )[0]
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
                if humidity_cube is not None:
                    dewpoint_c = _specific_humidity_dewpoint_celsius(
                        np.asarray([temperature_c]),
                        np.asarray([humidity_c]),
                        np.asarray([pressure[observation_index]]),
                    )[0]
                else:
                    dewpoint_c = _model_dewpoint_celsius(
                        np.asarray([temperature_c]), np.asarray([humidity_c])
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
        "clamped_time_count": clamped_time_count,
        "model_time_missing": model_time_missing,
        "model_level_numbers": model_level_numbers,
        "model_level_pressures": model_level_pressures,
    }
    if has_vector_winds or has_speed_direction:
        diagnostics["model_wind_eastward"] = wind_eastward_profile
        diagnostics["model_wind_northward"] = wind_northward_profile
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
    with np.errstate(divide="ignore", invalid="ignore"):
        log_ratio = np.log(np.maximum(vapour_pressure, 1e-8) / 6.112)
        dewpoint_c = (243.5 * log_ratio) / (17.67 - log_ratio)
    return dewpoint_c


def _pressure_to_hpa(cube_or_values):
    """Convert pressure-like values or cubes to hPa."""
    if isinstance(cube_or_values, (iris.cube.Cube, iris.cube.CubeList)):
        cube = _first_cube(cube_or_values)
        values = _float_values(cube.data).squeeze().reshape(-1)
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


def _pressure_coordinate_profile(cube, launch_datetime=None):
    """Return a cube's native pressure coordinate in hPa, if it has one."""
    if not isinstance(cube, (iris.cube.Cube, iris.cube.CubeList)):
        return None
    cube = _nearest_time_slice(_first_cube(cube), launch_datetime)
    for candidate in ("pressure", "air_pressure"):
        if cube.coords(candidate):
            coordinate = cube.coord(candidate)
            pressure = np.asarray(coordinate.points, dtype=float).squeeze().reshape(-1)
            try:
                if coordinate.units.is_convertible("Pa"):
                    pressure = coordinate.units.convert(pressure, "hPa")
            except (TypeError, ValueError):
                pass
            return pressure
    return None


def _components_from_speed_direction(speed, direction):
    """Convert speed and meteorological from-direction to east/north components."""
    angle = np.deg2rad(np.mod(direction, 360.0))
    return -speed * np.sin(angle), -speed * np.cos(angle)


def _thin_wind_barbs(barbs, max_barbs=40, *, min_log_pressure_separation=0.025):
    """Select non-overlapping native levels evenly in log pressure."""
    if not barbs:
        return []
    log_pressure = np.log(np.asarray([barb[2] for barb in barbs], dtype=float))
    pressure_span = float(log_pressure.max() - log_pressure.min())
    non_overlapping_limit = (
        int(pressure_span / min_log_pressure_separation) + 1
        if pressure_span > 0.0
        else 1
    )
    target_count = min(len(barbs), max_barbs, non_overlapping_limit)
    if target_count == len(barbs) and (
        len(barbs) == 1
        or np.all(np.diff(np.sort(log_pressure)) >= min_log_pressure_separation)
    ):
        return barbs

    target_pressure = np.linspace(log_pressure.min(), log_pressure.max(), target_count)
    selected = []
    for target in target_pressure:
        available = [
            index
            for index in range(log_pressure.size)
            if index not in selected
            and all(
                abs(log_pressure[index] - log_pressure[chosen])
                >= min_log_pressure_separation
                for chosen in selected
            )
        ]
        if available:
            selected.append(
                min(available, key=lambda index: abs(log_pressure[index] - target))
            )
    return [barbs[index] for index in sorted(selected)]


def _pressure_limits(pressure):
    """Return finite pressure limits suitable for wind-barb thinning."""
    pressure = np.asarray(pressure, dtype=float).reshape(-1)
    pressure = pressure[np.isfinite(pressure) & (pressure > 0.0)]
    if pressure.size == 0:
        return None
    return float(pressure.min()), float(pressure.max())


def _wind_barb_triples(
    pressure,
    speed=None,
    direction=None,
    eastward=None,
    northward=None,
    *,
    launch_datetime=None,
    observed=False,
    max_barbs=40,
    pressure_limits=None,
):
    """Build Tephi wind-barb triples from speed/direction or vector components."""
    pressure = _pressure_to_hpa(pressure)
    speed_values, speed_units = _wind_values_and_units(speed, launch_datetime, observed)
    direction_values, direction_units = _wind_values_and_units(
        direction, launch_datetime, observed
    )
    eastward_values, eastward_units = _wind_values_and_units(
        eastward, launch_datetime, observed
    )
    northward_values, northward_units = _wind_values_and_units(
        northward, launch_datetime, observed
    )

    has_components = eastward_values.size > 0 and northward_values.size > 0
    if has_components:
        component_size = min(eastward_values.size, northward_values.size)
        eastward_values = _convert_wind_units(
            eastward_values[:component_size], eastward_units, "m s-1"
        )
        northward_values = _convert_wind_units(
            northward_values[:component_size], northward_units, "m s-1"
        )
        component_speed = np.hypot(eastward_values, northward_values) * 1.9438444924406
        component_direction = np.mod(
            np.rad2deg(np.arctan2(-eastward_values, -northward_values)),
            360.0,
        )
    else:
        component_speed = np.empty(0, dtype=float)
        component_direction = np.empty(0, dtype=float)

    if speed_values.size and direction_values.size:
        direct_size = min(speed_values.size, direction_values.size)
        speed_values = _convert_wind_units(
            speed_values[:direct_size],
            speed_units,
            "knots",
            unitless_scale=1.9438444924406,
        ).copy()
        direction_values = _convert_wind_units(
            direction_values[:direct_size], direction_units, "degrees"
        ).copy()
        if has_components:
            component_size = min(component_speed.size, direct_size)
            direct_speed = speed_values[:component_size]
            direct_direction = direction_values[:component_size]
            missing_speed = ~np.isfinite(direct_speed)
            missing_direction = ~np.isfinite(direct_direction)
            direct_speed[missing_speed] = component_speed[:component_size][
                missing_speed
            ]
            direct_direction[missing_direction] = component_direction[:component_size][
                missing_direction
            ]
    elif has_components:
        speed_values = component_speed
        direction_values = component_direction
    else:
        return []

    common_size = min(pressure.size, speed_values.size, direction_values.size)
    pressure = pressure[:common_size]
    speed_values = speed_values[:common_size]
    direction_values = np.mod(direction_values[:common_size], 360.0)
    valid = (
        np.isfinite(pressure)
        & (pressure > 0.0)
        & np.isfinite(speed_values)
        & (speed_values >= 0.0)
        & np.isfinite(direction_values)
    )
    if pressure_limits is not None:
        lower_pressure, upper_pressure = sorted(pressure_limits)
        valid &= (pressure >= lower_pressure) & (pressure <= upper_pressure)
    order = np.argsort(pressure[valid])[::-1]
    barbs = [
        (
            float(speed_values[valid][index]),
            float(direction_values[valid][index]),
            float(pressure[valid][index]),
        )
        for index in order
    ]
    return _thin_wind_barbs(barbs, max_barbs=max_barbs)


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
    saturation_vapour_pressure = vapor_pressure_water
    vapour_pressure = saturation_vapour_pressure * humidity / 100.0

    with np.errstate(divide="ignore", invalid="ignore"):
        log_ratio = np.log(vapour_pressure / 6.112)
        return (243.5 * log_ratio) / (17.67 - log_ratio)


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


def _profile_at_or_below_surface_limit(profile, pressure_limit):
    """Keep profile values at or above the requested minimum pressure."""
    profile = np.asarray(profile, dtype=float)
    if profile.ndim != 2 or profile.shape[1] != 2 or not profile.size:
        return profile
    return profile[profile[:, 0] >= pressure_limit]


def _minimum_tephigram_pressure(observed_pressure, default=100.0):
    """Use 100 hPa unless the observed profile terminates above it."""
    pressure = np.asarray(observed_pressure, dtype=float)
    finite = pressure[np.isfinite(pressure) & (pressure > 0.0)]
    if finite.size == 0:
        return default
    return max(default, float(np.min(finite)))


def _set_tephigram_bottom_pressure(tephigram, target_pressure):
    """Set the lower plot edge to a target pressure at the axes midpoint."""
    from tephi.transforms import convert_Tt2pT, convert_xy2Tt

    x0, x1 = tephigram.get_xlim()
    y0, y1 = tephigram.get_ylim()
    midpoint_x = x0 + (x1 - x0) / 2.0

    def pressure_at(y_value):
        temperature, theta = convert_xy2Tt(midpoint_x, y_value)
        return float(convert_Tt2pT(temperature, theta)[0])

    current_pressure = pressure_at(y0)
    if np.isclose(current_pressure, target_pressure):
        return

    span = max(y1 - y0, 1.0)
    low = y0
    if current_pressure < target_pressure:
        step = span
        while pressure_at(low - step) < target_pressure:
            step *= 2.0
        high = low
        low -= step
    else:
        high = min(y1, y0 + span)
        while pressure_at(high) > target_pressure and high < y1 + span:
            high += span

    for _ in range(60):
        midpoint = (low + high) / 2.0
        if pressure_at(midpoint) > target_pressure:
            low = midpoint
        else:
            high = midpoint
    tephigram.set_ylim((low, y1))


def _trajectory_values(values):
    """Return one-dimensional trajectory values, preserving missing positions."""
    if values is None:
        return np.empty(0, dtype=float)
    if isinstance(values, (iris.cube.Cube, iris.cube.CubeList)):
        values = _first_cube(values)
        values = _float_values(values.data).squeeze().reshape(-1)
    else:
        values = np.asarray(values).squeeze().reshape(-1)
    try:
        numeric = np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        return np.empty(0, dtype=float)
    return numeric


def _trajectory_range_km(values, *, legacy_mislabelled_km=False):
    """Return trajectory range in kilometres, handling legacy metre metadata."""
    numeric = _trajectory_values(values)
    if numeric.size == 0:
        return numeric

    units = None
    if isinstance(values, (iris.cube.Cube, iris.cube.CubeList)):
        units = _first_cube(values).units

    if units is not None and units.is_convertible("km"):
        cube = _first_cube(values)
        legacy_mislabelled_km = legacy_mislabelled_km or bool(
            cube.attributes.get("range_units_are_km", False)
        )
        if units.is_convertible("m") and legacy_mislabelled_km:
            return numeric
        return np.asarray(units.convert(numeric, "km"), dtype=float)

    # Unitless profile values follow the historical plotting convention:
    # plausible kilometre magnitudes are already in km; metre magnitudes are not.
    if np.nanmax(np.abs(numeric)) >= 1000.0:
        return numeric / 1000.0
    return numeric


def _coordinate_edges(points):
    """Infer coordinate edges from regularly spaced one-dimensional points."""
    points = np.asarray(points, dtype=float).reshape(-1)
    if points.size == 1:
        return None
    edges = np.empty(points.size + 1, dtype=float)
    edges[1:-1] = (points[:-1] + points[1:]) / 2.0
    edges[0] = points[0] - (edges[1] - points[0])
    edges[-1] = points[-1] + (points[-1] - edges[-2])
    return edges


def _grid_longitude_latitude(model_cube, x_values, y_values):
    """Transform model x/y coordinate values to longitude/latitude."""
    y_name, x_name = get_cube_yxcoordname(model_cube)
    y_coord = model_cube.coord(y_name)
    x_coord = model_cube.coord(x_name)
    x_values = np.asarray(x_values, dtype=float)
    y_values = np.asarray(y_values, dtype=float)
    x_values, y_values = np.broadcast_arrays(x_values, y_values)

    coord_system = x_coord.coord_system or y_coord.coord_system
    if coord_system is None:
        return x_values, y_values
    if x_name in {"longitude", "grid_longitude"} and np.nanmax(x_values) > 180.0:
        x_values = np.mod(x_values + 180.0, 360.0) - 180.0

    import cartopy.crs as ccrs

    transformed = ccrs.PlateCarree().transform_points(
        coord_system.as_cartopy_crs(),
        x_values,
        y_values,
    )
    return transformed[..., 0], transformed[..., 1]


def _model_grid_geometry(model_cube, y_indices, x_indices):
    """Return selected model centres and available grid-cell boundaries."""
    y_name, x_name = get_cube_yxcoordname(model_cube)
    y_coord = model_cube.coord(y_name)
    x_coord = model_cube.coord(x_name)
    pairs = np.unique(np.column_stack((y_indices, x_indices)), axis=0)
    pairs = pairs[(pairs[:, 0] >= 0) & (pairs[:, 1] >= 0)]
    if pairs.size == 0:
        raise ValueError("No selected model grid cells are available")

    y_points = np.asarray(y_coord.points)
    x_points = np.asarray(x_coord.points)
    if y_points.ndim == 1 and x_points.ndim == 1:
        selected_x = x_points[pairs[:, 1]]
        selected_y = y_points[pairs[:, 0]]
    elif y_points.shape == x_points.shape and y_points.ndim >= 2:
        selected_x = x_points[pairs[:, 0], pairs[:, 1]]
        selected_y = y_points[pairs[:, 0], pairs[:, 1]]
    else:
        raise ValueError("Model latitude and longitude coordinates are not aligned")
    centre_lon, centre_lat = _grid_longitude_latitude(
        model_cube, selected_x, selected_y
    )

    boundaries = []
    approximate_boundaries = False
    y_min = max(int(pairs[:, 0].min()) - 1, 0)
    y_max = min(int(pairs[:, 0].max()) + 1, y_points.shape[0] - 1)
    x_min = max(int(pairs[:, 1].min()) - 1, 0)
    x_max = min(int(pairs[:, 1].max()) + 1, x_points.shape[-1] - 1)

    if y_coord.has_bounds() and x_coord.has_bounds():
        y_bounds = np.asarray(y_coord.bounds)
        x_bounds = np.asarray(x_coord.bounds)
        if y_points.ndim == 1 and x_points.ndim == 1:
            for y_index in range(y_min, y_max + 1):
                for x_index in range(x_min, x_max + 1):
                    y0, y1 = y_bounds[y_index]
                    x0, x1 = x_bounds[x_index]
                    boundaries.append(
                        (
                            np.asarray([x0, x1, x1, x0, x0]),
                            np.asarray([y0, y0, y1, y1, y0]),
                        )
                    )
        elif (
            y_bounds.shape == x_bounds.shape
            and y_bounds.ndim >= 3
            and y_bounds.shape[-1] >= 3
        ):
            for y_index in range(y_min, y_max + 1):
                for x_index in range(x_min, x_max + 1):
                    polygon_x = np.asarray(x_bounds[y_index, x_index]).reshape(-1)
                    polygon_y = np.asarray(y_bounds[y_index, x_index]).reshape(-1)
                    if polygon_x.size == polygon_y.size:
                        boundaries.append(
                            (
                                np.concatenate((polygon_x, polygon_x[:1])),
                                np.concatenate((polygon_y, polygon_y[:1])),
                            )
                        )
    elif y_points.ndim == 1 and x_points.ndim == 1:
        x_edges = _coordinate_edges(x_points)
        y_edges = _coordinate_edges(y_points)
        if x_edges is not None and y_edges is not None:
            approximate_boundaries = True
            for y_index in range(y_min, y_max + 1):
                for x_index in range(x_min, x_max + 1):
                    boundaries.append(
                        (
                            np.asarray(
                                [
                                    x_edges[x_index],
                                    x_edges[x_index + 1],
                                    x_edges[x_index + 1],
                                    x_edges[x_index],
                                    x_edges[x_index],
                                ]
                            ),
                            np.asarray(
                                [
                                    y_edges[y_index],
                                    y_edges[y_index],
                                    y_edges[y_index + 1],
                                    y_edges[y_index + 1],
                                    y_edges[y_index],
                                ]
                            ),
                        )
                    )

    transformed_boundaries = []
    for boundary_x, boundary_y in boundaries:
        boundary_lon, boundary_lat = _grid_longitude_latitude(
            model_cube, boundary_x, boundary_y
        )
        transformed_boundaries.append((boundary_lon, boundary_lat))

    return {
        "pairs": pairs,
        "longitude": np.asarray(centre_lon, dtype=float),
        "latitude": np.asarray(centre_lat, dtype=float),
        "boundaries": transformed_boundaries,
        "approximate_boundaries": approximate_boundaries,
    }


def _model_level_crossings(
    obs_pressure,
    obs_latitude,
    obs_longitude,
    model_level_numbers,
    model_level_pressures,
    *,
    max_annotations=12,
):
    """Locate a sensible subset of UM level crossings along an observed ascent."""
    observed = np.asarray(obs_pressure, dtype=float).reshape(-1)
    latitude = np.asarray(obs_latitude, dtype=float).reshape(-1)
    longitude = np.asarray(obs_longitude, dtype=float).reshape(-1)
    levels = np.asarray(model_level_numbers, dtype=int).reshape(-1)
    level_pressures = np.asarray(model_level_pressures, dtype=float)
    if (
        level_pressures.ndim != 2
        or level_pressures.shape != (observed.size, levels.size)
        or latitude.size != observed.size
        or longitude.size != observed.size
    ):
        return []

    crossings = []
    for level_index, level_number in enumerate(levels):
        model_pressure = level_pressures[:, level_index]
        valid = (
            np.isfinite(observed)
            & np.isfinite(model_pressure)
            & np.isfinite(latitude)
            & np.isfinite(longitude)
        )
        for index in np.flatnonzero(valid[:-1] & valid[1:]):
            lower_delta = observed[index] - model_pressure[index]
            upper_delta = observed[index + 1] - model_pressure[index + 1]
            if lower_delta * upper_delta > 0.0:
                continue
            denominator = lower_delta - upper_delta
            fraction = (
                0.0
                if denominator == 0.0
                else np.clip(lower_delta / denominator, 0.0, 1.0)
            )
            crossings.append(
                {
                    "level": int(level_number),
                    "pressure": float(
                        np.interp(
                            fraction,
                            [0.0, 1.0],
                            [
                                model_pressure[index],
                                model_pressure[index + 1],
                            ],
                        )
                    ),
                    "latitude": float(
                        latitude[index]
                        + fraction * (latitude[index + 1] - latitude[index])
                    ),
                    "longitude": float(
                        longitude[index]
                        + fraction * (longitude[index + 1] - longitude[index])
                    ),
                }
            )
            break

    crossings.sort(key=lambda crossing: crossing["level"])
    preferred = [
        crossing
        for crossing in crossings
        if crossing["level"] == 10
        or (crossing["level"] >= 20 and crossing["level"] % 10 == 0)
    ]
    if not preferred:
        preferred = crossings
    if len(preferred) > max_annotations:
        preferred = [
            crossing
            for index, crossing in enumerate(preferred)
            if index % int(np.ceil(len(preferred) / max_annotations)) == 0
        ]
    return preferred[:max_annotations]


def plot_radiosonde_trajectory_model_grid(
    model_cube,
    obs_pressure,
    obs_latitude,
    obs_longitude,
    collocation_diagnostics,
    filename,
    title="Radiosonde trajectory on model grid",
):
    """Plot a radiosonde trajectory and the model cells used for collocation."""
    import cartopy.crs as ccrs
    from cartopy.mpl.ticker import LatitudeFormatter, LongitudeFormatter

    pressure = _pressure_to_hpa(obs_pressure).reshape(-1)
    latitude = np.asarray(obs_latitude, dtype=float).reshape(-1)
    longitude = np.asarray(obs_longitude, dtype=float).reshape(-1)
    y_indices = np.asarray(collocation_diagnostics["grid_y_indices"], dtype=int)
    x_indices = np.asarray(collocation_diagnostics["grid_x_indices"], dtype=int)
    common_size = min(
        pressure.size,
        latitude.size,
        longitude.size,
        y_indices.size,
        x_indices.size,
    )
    pressure = pressure[:common_size]
    latitude = latitude[:common_size]
    longitude = longitude[:common_size]
    y_indices = y_indices[:common_size]
    x_indices = x_indices[:common_size]
    valid_trajectory = (
        np.isfinite(pressure) & np.isfinite(latitude) & np.isfinite(longitude)
    )
    if not np.any(valid_trajectory):
        raise ValueError("No finite radiosonde trajectory coordinates are available")

    grid = _model_grid_geometry(model_cube, y_indices, x_indices)
    logger.info(
        "Plotted %d unique model grid points selected during collocation",
        len(grid["pairs"]),
    )
    figure = plt.figure(figsize=(8, 7), dpi=150)
    axes = figure.add_subplot(1, 1, 1, projection=ccrs.PlateCarree())

    boundary_label = (
        "Approximate model grid-cell boundaries"
        if grid["approximate_boundaries"]
        else "Model grid-cell boundaries"
    )
    for boundary_index, (boundary_lon, boundary_lat) in enumerate(grid["boundaries"]):
        axes.plot(
            boundary_lon,
            boundary_lat,
            color="0.7",
            linewidth=0.5,
            transform=ccrs.PlateCarree(),
            label=boundary_label if boundary_index == 0 else None,
        )

    axes.scatter(
        grid["longitude"],
        grid["latitude"],
        s=12,
        color="black",
        marker="o",
        label="Selected model grid points",
        transform=ccrs.PlateCarree(),
        zorder=4,
    )
    for label, lower_pressure, upper_pressure, color in PRESSURE_BANDS:
        in_band = (
            valid_trajectory
            & (pressure >= lower_pressure)
            & (pressure < upper_pressure)
        )
        if np.any(in_band):
            axes.plot(
                longitude[in_band],
                latitude[in_band],
                color=color,
                linewidth=2.0,
                label=label,
                transform=ccrs.PlateCarree(),
                zorder=3,
            )

    level_crossings = _model_level_crossings(
        pressure,
        latitude,
        longitude,
        collocation_diagnostics.get("model_level_numbers", ()),
        collocation_diagnostics.get("model_level_pressures", ()),
    )
    if level_crossings:
        axes.scatter(
            [crossing["longitude"] for crossing in level_crossings],
            [crossing["latitude"] for crossing in level_crossings],
            s=16,
            marker="D",
            facecolor="white",
            edgecolor="black",
            linewidth=0.8,
            label="UM model-level crossings",
            transform=ccrs.PlateCarree(),
            zorder=6,
        )
        for crossing_index, crossing in enumerate(level_crossings):
            x_offset = 6 if crossing_index % 2 == 0 else -6
            axes.annotate(
                f"L{crossing['level']}",
                (crossing["longitude"], crossing["latitude"]),
                xycoords=ccrs.PlateCarree()._as_mpl_transform(axes),
                xytext=(x_offset, 4),
                horizontalalignment="left" if x_offset > 0 else "right",
                textcoords="offset points",
                fontsize=6,
                fontweight="bold",
                bbox={
                    "facecolor": "white",
                    "edgecolor": "none",
                    "alpha": 0.75,
                    "pad": 0.2,
                },
                zorder=7,
            )

    valid_positions = np.flatnonzero(valid_trajectory)
    launch_index = valid_positions[0]
    final_index = valid_positions[-1]
    axes.plot(
        longitude[launch_index],
        latitude[launch_index],
        marker="^",
        markersize=5,
        color="green",
        label="Launch",
        transform=ccrs.PlateCarree(),
        zorder=5,
    )
    axes.plot(
        longitude[final_index],
        latitude[final_index],
        marker="s",
        markersize=5,
        color="red",
        label="Final position",
        transform=ccrs.PlateCarree(),
        zorder=5,
    )

    extent_longitudes = [longitude[valid_trajectory], grid["longitude"]]
    extent_latitudes = [latitude[valid_trajectory], grid["latitude"]]
    for boundary_lon, boundary_lat in grid["boundaries"]:
        extent_longitudes.append(boundary_lon)
        extent_latitudes.append(boundary_lat)
    all_longitudes = np.concatenate(extent_longitudes)
    all_latitudes = np.concatenate(extent_latitudes)
    longitude_padding = max(float(np.ptp(all_longitudes)) * 0.08, 0.005)
    latitude_padding = max(float(np.ptp(all_latitudes)) * 0.08, 0.005)
    axes.set_extent(
        [
            np.nanmin(all_longitudes) - longitude_padding,
            np.nanmax(all_longitudes) + longitude_padding,
            np.nanmin(all_latitudes) - latitude_padding,
            np.nanmax(all_latitudes) + latitude_padding,
        ],
        crs=ccrs.PlateCarree(),
    )
    axes.set_aspect("equal")
    gridlines = axes.gridlines(
        draw_labels=True,
        linewidth=0.4,
        color="0.8",
        linestyle=":",
    )
    gridlines.xlabel_style = {"size": 9}
    gridlines.ylabel_style = {"size": 9}
    gridlines.top_labels = False
    gridlines.right_labels = False
    gridlines.xformatter = LongitudeFormatter()
    gridlines.yformatter = LatitudeFormatter()
    axes.legend(loc="best", fontsize="xx-small")
    axes.set_title(title)

    figure.savefig(filename, dpi=150, bbox_inches="tight")
    plt.close(figure)
    return filename


def plot_radiosonde_trajectory(
    obs_azimuth,
    obs_range,
    obs_pressure=None,
    filename=None,
    title="Observed radiosonde displacement",
):
    """Plot a radiosonde launch-relative polar trajectory."""
    azimuth = _trajectory_values(obs_azimuth)
    trajectory_range = _trajectory_range_km(obs_range)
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

    figure = plt.figure(figsize=(7, 7), dpi=150)
    axis = figure.add_subplot(1, 1, 1, projection="polar")
    theta = np.deg2rad(azimuth)
    valid_position = np.isfinite(azimuth) & np.isfinite(trajectory_range)
    has_pressure = np.isfinite(pressure).any()
    if has_pressure:
        for label, lower_pressure, upper_pressure, color in PRESSURE_BANDS:
            in_band = (
                valid_position
                & np.isfinite(pressure)
                & (pressure >= lower_pressure)
                & (pressure < upper_pressure)
            )
            if np.any(in_band):
                axis.plot(
                    theta[in_band],
                    trajectory_range[in_band],
                    color=color,
                    linewidth=2.0,
                    label=label,
                )
        axis.legend(loc="lower left", fontsize="small")
    else:
        axis.plot(
            theta[valid_position],
            trajectory_range[valid_position],
            color="royalblue",
            linewidth=2.0,
            label="Observed trajectory",
        )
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
    obs_time=None,
    latitude=None,
    longitude=None,
    filename=None,
    trajectory_following=False,
    obs_wind_speed=None,
    obs_wind_direction=None,
    obs_eastward_wind=None,
    obs_northward_wind=None,
    model_wind_speed=None,
    model_wind_direction=None,
    model_eastward_wind=None,
    model_northward_wind=None,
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
    obs_wind_barbs = _wind_barb_triples(
        obs_p,
        speed=obs_wind_speed,
        direction=obs_wind_direction,
        eastward=obs_eastward_wind,
        northward=obs_northward_wind,
        launch_datetime=launch_datetime,
        observed=True,
    )
    model_wind_barbs = []

    trajectory_model_profile = None
    trajectory_latitude_values = None
    trajectory_longitude_values = None

    model_temp_cube = _selected_model_cube(model_temperature, None, optional=False)
    model_name = (
        model_temp_cube.attributes.get("model_name")
        if model_temp_cube is not None
        else None
    )
    (
        model_rh_cube,
        model_q_cube,
        model_pressure_cube,
        model_exner_cube,
        model_wind_speed_cube,
        model_wind_direction_cube,
        model_eastward_wind_cube,
        model_northward_wind_cube,
    ) = (
        _selected_model_cube(value, model_name, optional=optional)
        for value, optional in (
            (model_relative_humidity, True),
            (model_specific_humidity, True),
            (model_pressure, True),
            (model_exner, True),
            (model_wind_speed, True),
            (model_wind_direction, True),
            (model_eastward_wind, True),
            (model_northward_wind, True),
        )
    )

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
            or (
                model_exner_cube is None
                and model_pressure_cube is None
                and requires_exner
            )
            or (model_q_cube is None and model_rh_cube is None)
        ):
            raise ValueError(
                "Trajectory-following collocation requires observed latitude, "
                "longitude, model temperature and humidity, plus model pressure "
                "information (explicit pressure, Exner pressure, or pressure cube)"
            )
        trajectory_obs_time = _trajectory_observation_time(
            obs_time,
            obs_pressure,
            obs_latitude,
            obs_longitude,
        )
        if isinstance(obs_latitude, (iris.cube.Cube, iris.cube.CubeList)):
            latitude_values = _float_values(_first_cube(obs_latitude).data).reshape(-1)
        else:
            latitude_values = _float_values(obs_latitude).reshape(-1)
        if isinstance(obs_longitude, (iris.cube.Cube, iris.cube.CubeList)):
            longitude_values = _float_values(_first_cube(obs_longitude).data).reshape(
                -1
            )
        else:
            longitude_values = _float_values(obs_longitude).reshape(-1)
        trajectory_latitude_values = latitude_values
        trajectory_longitude_values = longitude_values
        trajectory_model_profile = collocate_model_trajectory(
            model_temp_cube,
            model_q_cube,
            model_exner_cube,
            model_pressure_cube,
            obs_p,
            latitude_values,
            longitude_values,
            trajectory_obs_time,
            wind_speed_cube=model_wind_speed_cube,
            wind_direction_cube=model_wind_direction_cube,
            eastward_wind_cube=model_eastward_wind_cube,
            northward_wind_cube=model_northward_wind_cube,
            relative_humidity_cube=model_rh_cube,
        )
        if "model_wind_eastward" in trajectory_model_profile[2]:
            model_wind_barbs = _wind_barb_triples(
                obs_p,
                eastward=trajectory_model_profile[2]["model_wind_eastward"],
                northward=trajectory_model_profile[2]["model_wind_northward"],
                max_barbs=len(obs_wind_barbs) or 40,
                pressure_limits=_pressure_limits(obs_p),
            )

    if not trajectory_following:
        (
            model_temp_cube,
            model_rh_cube,
            model_q_cube,
            model_pressure_cube,
            model_exner_cube,
            model_wind_speed_cube,
            model_wind_direction_cube,
            model_eastward_wind_cube,
            model_northward_wind_cube,
        ) = (
            _nearest_grid_point_cube(cube, latitude, longitude, launch_datetime)
            for cube in (
                model_temp_cube,
                model_rh_cube,
                model_q_cube,
                model_pressure_cube,
                model_exner_cube,
                model_wind_speed_cube,
                model_wind_direction_cube,
                model_eastward_wind_cube,
                model_northward_wind_cube,
            )
        )

    if trajectory_model_profile is not None:
        trajectory_temperature, trajectory_dewpoint, trajectory_diagnostics = (
            trajectory_model_profile
        )
        logger.info(
            "Trajectory model collocation: %d/%d valid samples, %d "
            "outside model time range, %d clamped to nearest model endpoint, "
            "%d horizontal grid points; "
            "mean separation lon=%s lat=%s",
            np.isfinite(trajectory_temperature).sum(),
            trajectory_temperature.size,
            trajectory_diagnostics["out_of_range_count"],
            trajectory_diagnostics["clamped_time_count"],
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
        model_coordinate_pressure = _pressure_coordinate_profile(model_temp_cube)
        if model_coordinate_pressure is not None:
            model_p = model_coordinate_pressure
        elif model_exner_cube is not None:
            model_p = _exner_to_pressure_hpa(
                np.asarray(model_exner_cube.data).squeeze()
            )
        elif model_pressure_cube is not None:
            model_p = _pressure_profile(model_pressure_cube, launch_datetime)
        elif model_pressure is not None:
            model_p = _pressure_profile(model_pressure, launch_datetime)
        else:
            model_p = np.asarray([], dtype=float)
        model_native_pressure = model_p.copy()

        if model_temp_cube is not None:
            if (
                model_temp_cube.name() == "air_potential_temperature"
                and model_exner_cube is not None
            ):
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

        valid_model = np.isfinite(model_p) & np.isfinite(model_t) & (model_p <= 1050.0)
        model_p = model_p[valid_model]
        model_t = model_t[valid_model]
        if model_td.size:
            model_td = model_td[:common_profile_size][valid_model]

        wind_reference_cube = (
            model_eastward_wind_cube
            if model_eastward_wind_cube is not None
            else model_wind_speed_cube
        )
        if wind_reference_cube is None:
            wind_reference_cube = model_wind_direction_cube
        if wind_reference_cube is None:
            wind_reference_cube = model_northward_wind_cube
        model_wind_pressure = _pressure_coordinate_profile(
            wind_reference_cube, launch_datetime
        )
        if model_wind_pressure is None:
            pressure_reference_cube = model_exner_cube
            if pressure_reference_cube is None:
                pressure_reference_cube = model_pressure_cube
            if pressure_reference_cube is None:
                pressure_reference_cube = model_temp_cube
            model_wind_pressure = _align_model_profile_levels(
                model_native_pressure,
                pressure_reference_cube,
                wind_reference_cube,
            )
        model_wind_barbs = _wind_barb_triples(
            model_wind_pressure,
            speed=(_selected_model_input(model_wind_speed_cube, model_wind_speed)),
            direction=(
                _selected_model_input(model_wind_direction_cube, model_wind_direction)
            ),
            eastward=(
                _selected_model_input(model_eastward_wind_cube, model_eastward_wind)
            ),
            northward=(
                _selected_model_input(model_northward_wind_cube, model_northward_wind)
            ),
            launch_datetime=launch_datetime,
            max_barbs=len(obs_wind_barbs) or 40,
            pressure_limits=_pressure_limits(obs_p),
        )

    obs_temp_profile = _profile_pair(obs_p, obs_t)
    obs_dew_profile = _profile_pair(obs_p, obs_td)
    model_temp_profile = _profile_pair(model_p, model_t)
    model_dew_profile = _profile_pair(model_p, model_td)
    pressure_limit = _minimum_tephigram_pressure(obs_p)
    obs_temp_profile = _profile_at_or_below_surface_limit(
        obs_temp_profile, pressure_limit
    )
    obs_dew_profile = _profile_at_or_below_surface_limit(
        obs_dew_profile, pressure_limit
    )
    model_temp_profile = _profile_at_or_below_surface_limit(
        model_temp_profile, pressure_limit
    )
    model_dew_profile = _profile_at_or_below_surface_limit(
        model_dew_profile, pressure_limit
    )

    figure = plt.figure(figsize=(7, 7), dpi=150)
    tephigram = tephi.TephiAxes()
    tephigram.add_isobars(min_theta=-50)
    wet_adiabat_ticks = [-28, -21, -14, -7, 0, *range(7, 61, 7)]
    tephigram.add_wet_adiabats(
        ticks=wet_adiabat_ticks,
        nbins=len(wet_adiabat_ticks),
    )
    tephigram.add_mixing_ratios()
    observed_temperature_plot = tephigram.plot(
        obs_temp_profile,
        label="Observed",
        linewidth=2.0,
        linestyle="-",
        color="red",
    )
    wind_legend_handles = []
    if obs_wind_barbs:
        observed_temperature_plot.barbs(
            obs_wind_barbs,
            color="black",
            gutter=0.065,
            length=5,
            linewidth=0.8,
            zorder=12,
        )
        wind_legend_handles.append(
            Line2D(
                [],
                [],
                color="black",
                marker="|",
                linestyle="None",
                markersize=8,
                label="Observed wind",
            )
        )
    tephigram.plot(
        obs_dew_profile,
        linewidth=2.0,
        linestyle="-",
        color="blue",
    )
    if model_temp_profile.size:
        model_temperature_label = (
            "Trajectory model" if trajectory_following else "Single grid point model"
        )
        model_temperature_plot = tephigram.plot(
            model_temp_profile,
            label=model_temperature_label,
            linewidth=1.5,
            linestyle="--",
            color="red",
        )
        if model_wind_barbs:
            model_wind_gutter = 0.12
            model_temperature_plot.barbs(
                model_wind_barbs,
                color="white",
                gutter=model_wind_gutter,
                length=5,
                linewidth=2.0,
                zorder=12,
            )
            model_temperature_plot.barbs(
                model_wind_barbs,
                color="blue",
                gutter=model_wind_gutter,
                length=5,
                linewidth=0.8,
                zorder=13,
            )
            wind_legend_handles.append(
                Line2D(
                    [],
                    [],
                    color="blue",
                    linewidth=1.5,
                    label="Model wind",
                )
            )
    if model_dew_profile.size:
        tephigram.plot(
            model_dew_profile,
            linewidth=1.5,
            linestyle="--",
            color="blue",
        )
    observed_pressure_limits = _pressure_limits(obs_p)
    if observed_pressure_limits is not None:
        _set_tephigram_bottom_pressure(tephigram, observed_pressure_limits[1] + 5.0)
    for axis in tephigram.axis.values():
        axis.major_ticklabels.set_fontsize(8)
    handles, labels = tephigram.get_legend_handles_labels()
    profile_legend = tephigram.legend(
        handles,
        labels,
        loc="upper left",
        fancybox=True,
        shadow=True,
        fontsize="x-small",
    )

    title = get_recipe_metadata().get("title", "")
    if launch_datetime is not None:
        title = f"{title}\nLaunch: {launch_datetime}"
    tephigram.figure.suptitle(title)
    if wind_legend_handles:
        wind_legend = tephigram.legend(
            handles=wind_legend_handles,
            loc="lower left",
            ncol=len(wind_legend_handles),
            fontsize="x-small",
            framealpha=0.9,
        )
        tephigram.add_artist(wind_legend)
        tephigram.add_artist(profile_legend)

    if filename is None:
        filename = f"{slugify(title)}.png"
    figure.savefig(filename, dpi=150)
    plot_filenames = [Path(filename).name]

    if (
        trajectory_model_profile is not None
        and trajectory_latitude_values is not None
        and trajectory_longitude_values is not None
        and np.any(np.asarray(trajectory_diagnostics["grid_y_indices"]) >= 0)
    ):
        grid_filename = f"{str(filename).removesuffix('.png')}_model_grid.png"
        plot_radiosonde_trajectory_model_grid(
            model_temp_cube,
            obs_p,
            trajectory_latitude_values,
            trajectory_longitude_values,
            trajectory_diagnostics,
            filename=grid_filename,
            title=f"Trajectory-following model grid\n{title}",
        )
        plot_filenames.append(Path(grid_filename).name)

    if obs_azimuth is not None and obs_range is not None:
        trajectory_filename = str(filename).replace(".png", "_trajectory.png")
        plot_radiosonde_trajectory(
            obs_azimuth,
            obs_range,
            obs_pressure=obs_p,
            filename=trajectory_filename,
            title="",
        )
        plot_filenames.append(Path(trajectory_filename).name)
    plt.close(figure)

    if Path("meta.json").is_file():
        from CSET.operators.plot._common import (
            _append_to_plot_index,
            _make_plot_html_page,
        )

        complete_plot_index = _append_to_plot_index(plot_filenames)
        _make_plot_html_page(complete_plot_index)

    if isinstance(obs_pressure, (iris.cube.Cube, iris.cube.CubeList)):
        return obs_pressure
    return obs_pressure
