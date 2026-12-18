# © Crown copyright, Met Office (2022-2026) and CSET contributors.

"""Tests for tephigram plotting operator."""

import iris
import iris.coords
import iris.cube
import matplotlib.pyplot as plt
import numpy as np
import pytest

from CSET.operators.tephigram import (
    _exner_to_pressure_hpa,
    _launch_position,
    _log_pressure_interpolate,
    _model_dewpoint_celsius,
    _potential_temperature_to_celsius,
    _pressure_profile,
    _specific_humidity_dewpoint_celsius,
    _temperature_to_celsius,
    plot_tephigram,
)


def test_plot_tephigram_array_profiles(tmp_working_dir):
    """Plot array-based observed and model profiles."""
    pressure = np.array([1000.0, 900.0, 800.0])
    obs_temperature = np.array([20.0, 10.0, 2.0])
    obs_dewpoint = np.array([15.0, 5.0, -5.0])
    model_temperature = np.array([19.0, 9.0, 1.0])
    model_dewpoint = np.array([14.0, 4.0, -6.0])
    filename = tmp_working_dir / "tephigram.png"

    plot_tephigram(
        pressure,
        obs_temperature,
        obs_dewpoint,
        pressure,
        model_temperature,
        model_dewpoint,
        filename=str(filename),
    )

    assert filename.is_file()
    assert filename.stat().st_size > 0


def test_wind_barbs_convert_components_and_keep_native_pressures():
    """Convert m/s components to knots and retain their actual pressure levels."""
    from CSET.operators.tephigram import _wind_barb_triples

    barbs = _wind_barb_triples(
        iris.cube.Cube(np.array([100000.0]), long_name="air_pressure", units="Pa"),
        eastward=iris.cube.Cube(
            np.array([3.0]), long_name="eastward_wind", units="m s-1"
        ),
        northward=iris.cube.Cube(
            np.array([4.0]), long_name="northward_wind", units="m s-1"
        ),
    )

    assert len(barbs) == 1
    assert barbs[0][0] == pytest.approx(5.0 * 1.9438444924406)
    assert barbs[0][1] == pytest.approx(216.86989765)
    assert barbs[0][2] == pytest.approx(1000.0)


def test_wind_barbs_convert_speed_units_and_direction():
    """Convert direct m/s wind speed to knots and wrap direction."""
    from CSET.operators.tephigram import _wind_barb_triples

    barbs = _wind_barb_triples(
        np.array([900.0]),
        speed=iris.cube.Cube(np.array([10.0]), long_name="wind_speed", units="m s-1"),
        direction=iris.cube.Cube(
            np.array([370.0]), long_name="wind_from_direction", units="degree"
        ),
    )

    assert barbs == [
        (pytest.approx(10.0 * 1.9438444924406), pytest.approx(10.0), 900.0)
    ]


def test_wind_barbs_handle_missing_winds_and_thin_using_native_levels():
    """Skip missing winds and thin dense profiles without inventing levels."""
    from CSET.operators.tephigram import _wind_barb_triples

    assert _wind_barb_triples(np.array([1000.0, 900.0])) == []
    pressures = np.linspace(1000.0, 100.0, 100)
    barbs = _wind_barb_triples(
        pressures,
        speed=np.full(pressures.size, 5.0),
        direction=np.full(pressures.size, 180.0),
        max_barbs=20,
    )

    assert len(barbs) <= 20
    assert all(barb[2] in pressures for barb in barbs)
    assert [barb[2] for barb in barbs] == sorted(
        (barb[2] for barb in barbs), reverse=True
    )


def test_wind_barbs_match_requested_count_without_pressure_overlap():
    """Honor a requested visible count while enforcing pressure separation."""
    from CSET.operators.tephigram import _wind_barb_triples

    pressure = np.linspace(1000.0, 200.0, 100)
    barbs = _wind_barb_triples(
        pressure,
        speed=np.full(pressure.size, 5.0),
        direction=np.full(pressure.size, 180.0),
        max_barbs=40,
        pressure_limits=(200.0, 1000.0),
    )

    assert len(barbs) == 40
    log_separation = np.abs(np.diff(np.log([barb[2] for barb in barbs])))
    assert np.all(log_separation >= 0.025 - 1e-12)


def test_selected_model_input_does_not_fall_back_to_observation_cube():
    """Discard unmatched observation cubes from model wind arguments."""
    from CSET.operators.tephigram import _selected_model_input

    observation = iris.cube.Cube(np.array([5.0]), standard_name="wind_speed")
    supplied = iris.cube.CubeList([observation])
    model = iris.cube.Cube(np.array([6.0]), standard_name="wind_speed")
    values = np.array([7.0])

    assert _selected_model_input(None, supplied) is None
    assert _selected_model_input(model, supplied) is model
    assert _selected_model_input(None, values) is values


def test_plot_tephigram_draws_distinct_observed_and_model_barbs(
    tmp_working_dir, monkeypatch
):
    """Render the two wind sets in separate gutters with their requested colours."""
    import tephi.isopleths
    from matplotlib.axes import Axes

    calls = []
    legend_calls = []
    wet_adiabat_calls = []
    original_barbs = tephi.isopleths.Profile.barbs
    original_legend = Axes.legend
    original_wet_adiabats = tephi.TephiAxes.add_wet_adiabats

    def record_barbs(profile, barbs, **kwargs):
        calls.append((list(barbs), kwargs.copy()))
        return original_barbs(profile, barbs, **kwargs)

    monkeypatch.setattr(tephi.isopleths.Profile, "barbs", record_barbs)

    def record_wet_adiabats(axis, *args, **kwargs):
        wet_adiabat_calls.append(kwargs.copy())
        return original_wet_adiabats(axis, *args, **kwargs)

    monkeypatch.setattr(tephi.TephiAxes, "add_wet_adiabats", record_wet_adiabats)

    def record_legend(axis, *args, **kwargs):
        legend_calls.append((args, kwargs.copy()))
        return original_legend(axis, *args, **kwargs)

    monkeypatch.setattr(Axes, "legend", record_legend)
    pressure = np.array([1000.0, 900.0, 800.0, 700.0, 600.0, 500.0])
    filename = tmp_working_dir / "tephigram_winds.png"
    plot_tephigram(
        pressure,
        np.array([20.0, 14.0, 8.0, 2.0, -5.0, -15.0]),
        np.array([15.0, 9.0, 3.0, -3.0, -10.0, -20.0]),
        pressure,
        model_temperature=np.array([19.0, 13.0, 7.0, 1.0, -6.0, -16.0]),
        model_dewpoint=np.array([14.0, 8.0, 2.0, -4.0, -11.0, -21.0]),
        obs_wind_speed=np.full(pressure.size, 5.0),
        obs_wind_direction=np.full(pressure.size, 180.0),
        model_eastward_wind=np.full(pressure.size, 3.0),
        model_northward_wind=np.full(pressure.size, 4.0),
        filename=str(filename),
    )

    assert [kwargs["color"] for _, kwargs in calls] == ["black", "white", "blue"]
    assert wet_adiabat_calls[0]["ticks"]
    assert wet_adiabat_calls[0]["nbins"] == len(wet_adiabat_calls[0]["ticks"])
    assert calls[0][1]["gutter"] != calls[1][1]["gutter"]
    assert calls[1][1]["gutter"] == calls[2][1]["gutter"]
    wind_legends = [
        kwargs
        for _, kwargs in legend_calls
        if [handle.get_label() for handle in kwargs.get("handles", [])]
        == ["Observed wind", "Model wind"]
    ]
    assert len(wind_legends) == 1
    assert wind_legends[0]["loc"] == "lower left"
    profile_legends = [
        (args, kwargs)
        for args, kwargs in legend_calls
        if kwargs.get("loc") == "upper left"
    ]
    assert len(profile_legends) == 1
    assert list(profile_legends[0][0][1]) == ["Observed", "Trajectory model"] or list(
        profile_legends[0][0][1]
    ) == ["Observed", "Single grid point model"]
    assert filename.is_file() and filename.stat().st_size > 0


def test_tephigram_bottom_follows_observed_surface_pressure(
    tmp_working_dir, monkeypatch
):
    """Place the lower axes edge at five hPa above the observed maximum."""
    import tephi
    from tephi.transforms import convert_Tt2pT, convert_xy2Tt

    plotted_limits = {}
    original_set_ylim = tephi.TephiAxes.set_ylim

    def record_ylim(axis, bottom=None, top=None, **kwargs):
        result = original_set_ylim(axis, bottom, top, **kwargs)
        plotted_limits["ylim"] = axis.get_ylim()
        plotted_limits["xlim"] = axis.get_xlim()
        return result

    monkeypatch.setattr(tephi.TephiAxes, "set_ylim", record_ylim)
    filename = tmp_working_dir / "surface-pressure-limit.png"
    plot_tephigram(
        np.array([1000.0, 900.0]),
        np.array([20.0, 10.0]),
        np.array([15.0, 5.0]),
        filename=str(filename),
    )

    x = sum(plotted_limits["xlim"]) / 2.0
    bottom_y = plotted_limits["ylim"][0]
    temperature, theta = convert_xy2Tt(x, bottom_y)
    pressure = convert_Tt2pT(temperature, theta)[0]
    assert pressure == pytest.approx(1005.0, abs=0.05)


def test_model_temperature_kelvin_converts_to_celsius():
    """Convert Kelvin model temperatures, including masked and unitless values."""
    temperature = iris.cube.Cube(
        np.array([273.15, 283.15]),
        long_name="temperature_at_pressure_levels",
        units="K",
        dim_coords_and_dims=[
            (
                iris.coords.DimCoord(
                    [1000.0, 900.0], long_name="pressure", units="hPa"
                ),
                0,
            )
        ],
    )

    np.testing.assert_allclose(
        _temperature_to_celsius(temperature),
        [0.0, 10.0],
    )
    np.testing.assert_allclose(
        _temperature_to_celsius(np.array([273.15, 283.15])),
        [0.0, 10.0],
    )
    masked = iris.cube.Cube(
        np.ma.masked_equal(np.array([-9999.0, 283.15]), -9999.0),
        long_name="air_temperature",
        units="K",
    )
    converted = _temperature_to_celsius(masked)
    assert np.isnan(converted[0])
    np.testing.assert_allclose(converted[1], 10.0)


def test_plot_tephigram_accepts_air_pressure_coordinate(tmp_working_dir):
    """Use an air_pressure coordinate for fixed-column model profiles."""
    pressure = iris.coords.DimCoord(
        [1000.0, 900.0], long_name="air_pressure", units="hPa"
    )
    model_temperature = iris.cube.Cube(
        np.array([293.15, 283.15]),
        long_name="air_temperature",
        units="K",
        dim_coords_and_dims=[(pressure, 0)],
    )
    filename = tmp_working_dir / "air-pressure-coordinate.png"

    plot_tephigram(
        np.array([1000.0, 900.0]),
        np.array([20.0, 10.0]),
        np.array([15.0, 5.0]),
        model_temperature=model_temperature,
        model_dewpoint=np.array([14.0, 4.0]),
        filename=str(filename),
    )

    assert filename.is_file() and filename.stat().st_size > 0


def test_tephigram_profile_is_limited_by_observed_pressure():
    """Remove model and observed values above the selected pressure limit."""
    from CSET.operators.tephigram import (
        _minimum_tephigram_pressure,
        _profile_at_or_below_surface_limit,
    )

    profile = np.array([[500.0, 0.0], [200.0, -20.0], [100.0, -40.0]])

    assert _minimum_tephigram_pressure(np.array([1000.0, 50.0])) == 100.0
    assert _minimum_tephigram_pressure(np.array([1000.0, 250.0])) == 250.0
    np.testing.assert_array_equal(
        _profile_at_or_below_surface_limit(profile, 200.0),
        [[500.0, 0.0], [200.0, -20.0]],
    )


def test_model_temperature_cube_keeps_units_through_nearest_time_slice():
    """Preserve units when selecting a model time slice."""
    import datetime

    from CSET.operators.tephigram import _nearest_time_slice

    temperature = iris.cube.Cube(
        np.array([[273.15, 283.15], [274.15, 284.15]]),
        long_name="temperature_at_pressure_levels",
        units="K",
        dim_coords_and_dims=[
            (
                iris.coords.DimCoord(
                    [0, 1],
                    standard_name="time",
                    units="hours since 1970-01-01 00:00:00",
                ),
                0,
            ),
            (
                iris.coords.DimCoord(
                    [1000.0, 900.0],
                    long_name="pressure",
                    units="hPa",
                ),
                1,
            ),
        ],
    )

    sliced_cube = _nearest_time_slice(temperature, None)

    np.testing.assert_allclose(
        _temperature_to_celsius(sliced_cube),
        [0.0, 10.0, 1.0, 11.0],
    )

    sliced_cube = _nearest_time_slice(
        temperature,
        datetime.datetime(1970, 1, 1, 1),
    )

    np.testing.assert_allclose(
        _temperature_to_celsius(sliced_cube),
        [1.0, 11.0],
    )


def test_model_pressure_pascal_converts_to_hpa():
    """Convert cube and unitless model pressure to hectopascals."""
    from CSET.operators.tephigram import _pressure_to_hpa

    pressure = iris.cube.Cube(
        np.array([100000.0, 90000.0]),
        long_name="pressure",
        units="Pa",
        dim_coords_and_dims=[
            (
                iris.coords.DimCoord(
                    [100000.0, 90000.0], long_name="pressure", units="Pa"
                ),
                0,
            )
        ],
    )

    np.testing.assert_allclose(
        _pressure_profile(pressure, None),
        [1000.0, 900.0],
    )
    np.testing.assert_allclose(
        _pressure_to_hpa(np.array([100000.0, 90000.0])),
        [1000.0, 900.0],
    )


def test_subzero_dewpoint_uses_ice_saturation():
    """Derive water-based dewpoint consistently across temperature ranges."""
    temperature = np.array([-20.0, -10.0, 10.0])
    relative_humidity = np.array([50.0, 50.0, 50.0])

    dewpoint = _model_dewpoint_celsius(temperature, relative_humidity)

    assert np.all(np.isfinite(dewpoint))
    assert dewpoint[0] < temperature[0]
    assert dewpoint[1] < temperature[1]
    warm = _model_dewpoint_celsius(np.array([10.0, 20.0]), np.array([50.0, 50.0]))
    assert np.all(warm < np.array([10.0, 20.0]))
    positive = _model_dewpoint_celsius(np.array([10.0]), np.array([50.0]))
    negative = _model_dewpoint_celsius(np.array([-10.0]), np.array([50.0]))
    assert np.isfinite(positive).all() and np.isfinite(negative).all()


def test_potential_temperature_and_exner_convert_to_celsius():
    """Convert potential temperature and Exner pressure to Celsius."""
    theta = iris.cube.Cube(
        np.array([300.0, 280.0]),
        long_name="air_potential_temperature",
        units="K",
    )

    np.testing.assert_allclose(
        _potential_temperature_to_celsius(theta, np.array([1.0, 0.8])),
        [26.85, -49.15],
    )


def test_exner_pressure_conversion_returns_hpa():
    """Convert Exner pressure to hectopascals."""
    np.testing.assert_allclose(
        _exner_to_pressure_hpa(np.array([1.0, 0.8])),
        [1000.0, 457.8],
        rtol=1e-3,
    )


def test_specific_humidity_derives_model_dewpoint():
    """Derive model dewpoint from specific humidity."""
    dewpoint = _specific_humidity_dewpoint_celsius(
        np.array([20.0, 10.0]),
        np.array([0.010, 0.007]),
        np.array([1000.0, 900.0]),
    )

    assert np.all(np.isfinite(dewpoint))
    assert dewpoint[0] > 0.0
    assert dewpoint[1] > -10.0


def test_specific_humidity_dewpoint_is_temperature_independent():
    """Keep water-based dewpoint unchanged across the zero-Celsius boundary."""
    dewpoint = _specific_humidity_dewpoint_celsius(
        np.array([-1.0, 1.0]),
        np.array([0.007, 0.007]),
        np.array([900.0, 900.0]),
    )

    np.testing.assert_allclose(dewpoint[0], dewpoint[1])


def test_launch_position_uses_station_attributes():
    """Use station attributes or the first unmasked observed position."""
    pressure = iris.cube.Cube(
        np.array([100000.0]),
        long_name="air_pressure",
        units="Pa",
        attributes={
            "station_latitude": 51.241,
            "station_longitude": -1.777,
        },
    )

    latitude, longitude = _launch_position(None, None, pressure)

    assert latitude == 51.241
    assert longitude == -1.777
    latitude = iris.cube.Cube(
        np.ma.array([0.0, 50.0], mask=[True, False]), long_name="latitude"
    )
    longitude = iris.cube.Cube(
        np.ma.array([0.0, 1.0], mask=[True, False]), long_name="longitude"
    )

    assert _launch_position(latitude, longitude) == (50.0, 1.0)


def test_trajectory_range_converts_metres_to_kilometres():
    """Honour metres while supporting explicitly marked legacy kilometre data."""
    from CSET.operators.tephigram import _trajectory_range_km

    trajectory_range = iris.cube.Cube(
        np.array([0.0, 1000.0, 48298.0]),
        units="m",
    )

    np.testing.assert_allclose(
        _trajectory_range_km(trajectory_range),
        [0.0, 1.0, 48.298],
    )
    legacy = iris.cube.Cube(
        np.array([0.0, 50.0, 113.7]),
        units="m",
    )
    np.testing.assert_allclose(
        _trajectory_range_km(legacy, legacy_mislabelled_km=True),
        [0.0, 50.0, 113.7],
    )
    short = iris.cube.Cube(np.array([0.0, 500.0]), units="m")
    np.testing.assert_allclose(_trajectory_range_km(short), [0.0, 0.5])


def test_polar_trajectory_preserves_missing_alignment_and_draws_without_pressure(
    tmp_working_dir,
):
    """Align valid trajectory entries and plot when pressure is absent."""
    from CSET.operators.tephigram import (
        _trajectory_values,
        plot_radiosonde_trajectory,
    )

    filename = tmp_working_dir / "trajectory.png"
    plot_radiosonde_trajectory(
        np.array([0.0, np.nan, 90.0]),
        np.array([0.0, 1000.0, 2000.0]),
        filename=filename,
    )

    assert filename.is_file()
    values = _trajectory_values(np.array([0.0, np.nan, 90.0]))
    assert values.shape == (3,)
    assert np.isnan(values[1])


def test_model_grid_geometry_uses_collocation_indices():
    """Use only the grid indices selected by trajectory collocation."""
    from CSET.operators.tephigram import _model_grid_geometry

    latitude = iris.coords.DimCoord(
        [50.0, 51.0, 52.0],
        standard_name="latitude",
        units="degrees",
        bounds=[[49.5, 50.5], [50.5, 51.5], [51.5, 52.5]],
    )
    longitude = iris.coords.DimCoord(
        [1.0, 2.0, 3.0],
        standard_name="longitude",
        units="degrees",
        bounds=[[0.5, 1.5], [1.5, 2.5], [2.5, 3.5]],
    )
    model = iris.cube.Cube(
        np.ones((3, 3)),
        dim_coords_and_dims=[(latitude, 0), (longitude, 1)],
    )

    geometry = _model_grid_geometry(
        model,
        np.array([1, 1, 2, -1]),
        np.array([1, 1, 2, -1]),
    )

    np.testing.assert_array_equal(geometry["pairs"], [[1, 1], [2, 2]])
    np.testing.assert_array_equal(geometry["latitude"], [51.0, 52.0])
    np.testing.assert_array_equal(geometry["longitude"], [2.0, 3.0])
    assert geometry["boundaries"]
    assert geometry["approximate_boundaries"] is False


def test_model_grid_geometry_transforms_rotated_centres():
    """Transform selected rotated model centres to geographic coordinates."""
    import cartopy.crs as ccrs

    from CSET.operators.tephigram import _model_grid_geometry

    grid = iris.coord_systems.RotatedGeogCS(38.8, 177.9)
    latitude = iris.coords.DimCoord(
        [-1.0, 0.0, 1.0],
        standard_name="grid_latitude",
        units="degrees",
        coord_system=grid,
    )
    longitude = iris.coords.DimCoord(
        [359.0, 360.0, 361.0],
        standard_name="grid_longitude",
        units="degrees",
        coord_system=grid,
    )
    model = iris.cube.Cube(
        np.ones((3, 3)),
        dim_coords_and_dims=[(latitude, 0), (longitude, 1)],
    )

    geometry = _model_grid_geometry(model, np.array([1]), np.array([1]))
    expected = ccrs.PlateCarree().transform_point(
        0.0,
        latitude.points[1],
        grid.as_cartopy_crs(),
    )

    np.testing.assert_allclose(
        [geometry["longitude"][0], geometry["latitude"][0]],
        expected,
    )
    assert geometry["approximate_boundaries"] is True


def test_model_grid_geometry_uses_curvilinear_bounds():
    """Use supplied curvilinear bounds instead of approximating cells."""
    from CSET.operators.tephigram import _model_grid_geometry

    latitude_points = np.array([[50.0, 50.1], [51.0, 51.1]])
    longitude_points = np.array([[1.0, 2.0], [1.1, 2.1]])
    latitude_bounds = np.array(
        [
            [[49.5, 50.5, 50.5, 49.5], [49.6, 50.6, 50.6, 49.6]],
            [[50.5, 51.5, 51.5, 50.5], [50.6, 51.6, 51.6, 50.6]],
        ]
    )
    longitude_bounds = np.array(
        [
            [[0.5, 0.5, 1.5, 1.5], [1.5, 1.5, 2.5, 2.5]],
            [[0.6, 0.6, 1.6, 1.6], [1.6, 1.6, 2.6, 2.6]],
        ]
    )
    latitude = iris.coords.AuxCoord(
        latitude_points,
        standard_name="latitude",
        units="degrees",
        bounds=latitude_bounds,
    )
    longitude = iris.coords.AuxCoord(
        longitude_points,
        standard_name="longitude",
        units="degrees",
        bounds=longitude_bounds,
    )
    model = iris.cube.Cube(
        np.ones((2, 2)),
        aux_coords_and_dims=[(latitude, (0, 1)), (longitude, (0, 1))],
    )

    geometry = _model_grid_geometry(model, np.array([1]), np.array([1]))

    assert geometry["boundaries"]
    assert geometry["approximate_boundaries"] is False
    np.testing.assert_allclose(
        [geometry["longitude"][0], geometry["latitude"][0]],
        [2.1, 51.1],
    )


def test_plot_model_grid_uses_pressure_bands_and_trajectory_extent(
    tmp_path, monkeypatch
):
    """Plot selected cells, pressure colours, markers, and a tight extent."""
    from CSET.operators.tephigram import plot_radiosonde_trajectory_model_grid

    latitude = iris.coords.DimCoord(
        [50.0, 51.0], standard_name="latitude", units="degrees"
    )
    longitude = iris.coords.DimCoord(
        [1.0, 2.0], standard_name="longitude", units="degrees"
    )
    model = iris.cube.Cube(
        np.ones((2, 2)),
        dim_coords_and_dims=[(latitude, 0), (longitude, 1)],
    )
    model_levels = np.array([5, 10, 15, 20, 25, 30])
    diagnostics = {
        "grid_y_indices": np.array([0, 1, 1]),
        "grid_x_indices": np.array([0, 1, 1]),
        "model_level_numbers": model_levels,
        "model_level_pressures": np.array(
            [
                [850.0, 850.0, 850.0, 850.0, 850.0, 850.0],
                [750.0, 750.0, 750.0, 750.0, 750.0, 750.0],
                [750.0, 650.0, 550.0, 450.0, 350.0, 250.0],
            ]
        ),
    }
    monkeypatch.setattr("CSET.operators.tephigram.plt.close", lambda figure: None)

    filename = tmp_path / "trajectory_model_grid.png"
    plot_radiosonde_trajectory_model_grid(
        model,
        np.array([900.0, 700.0, 400.0]),
        np.array([50.1, 50.5, 51.1]),
        np.array([1.1, 1.5, 2.1]),
        diagnostics,
        filename,
    )

    figure = plt.gcf()
    axes = figure.axes[0]
    line_labels = {line.get_label(): line for line in axes.lines}
    assert "850 hPa to surface" in line_labels
    assert line_labels["850 hPa to surface"].get_color() == "green"
    assert "350–550 hPa" in line_labels
    assert line_labels["350–550 hPa"].get_color() == "royalblue"
    selected_cells = next(
        collection
        for collection in axes.collections
        if collection.get_label() == "Selected model grid points"
    )
    assert len(selected_cells.get_offsets()) == 2
    extent = axes.get_extent()
    assert extent[0] < 1.0 and extent[1] > 2.1
    assert extent[2] < 50.0 and extent[3] > 51.1
    assert "UM model-level crossings" in {
        collection.get_label() for collection in axes.collections
    }
    level_labels = {text.get_text() for text in axes.texts}
    assert level_labels <= {"L10", "L20", "L30"}
    annotations = [text for text in axes.texts if text.get_text().startswith("L")]
    assert any(text.get_horizontalalignment() == "left" for text in annotations)
    assert any(text.get_horizontalalignment() == "right" for text in annotations)
    assert all(text.get_fontsize() < 8 for text in axes.get_legend().get_texts())
    assert filename.is_file()
    monkeypatch.undo()
    plt.close(figure)


def test_plot_model_grid_rejects_missing_trajectory():
    """Reject plotting when no finite trajectory coordinates remain."""
    from CSET.operators.tephigram import plot_radiosonde_trajectory_model_grid

    model = iris.cube.Cube(
        np.ones((1, 1)),
        dim_coords_and_dims=[
            (
                iris.coords.DimCoord([50.0], standard_name="latitude", units="degrees"),
                0,
            ),
            (
                iris.coords.DimCoord([1.0], standard_name="longitude", units="degrees"),
                1,
            ),
        ],
    )

    with pytest.raises(ValueError, match="finite radiosonde trajectory"):
        plot_radiosonde_trajectory_model_grid(
            model,
            np.array([1000.0]),
            np.array([np.nan]),
            np.array([1.0]),
            {"grid_y_indices": [0], "grid_x_indices": [0]},
            "missing.png",
        )


def test_model_level_crossings_interpolate_along_trajectory():
    """Interpolate selected model-level crossings in horizontal space."""
    from CSET.operators.tephigram import _model_level_crossings

    crossings = _model_level_crossings(
        np.array([900.0, 700.0, 400.0]),
        np.array([50.0, 50.2, 50.6]),
        np.array([1.0, 1.4, 2.0]),
        np.array([5, 10, 20]),
        np.array(
            [
                [850.0, 850.0, 850.0],
                [750.0, 650.0, 650.0],
                [550.0, 450.0, 550.0],
            ]
        ),
        max_annotations=2,
    )

    assert len(crossings) == 2
    assert {crossing["level"] for crossing in crossings} == {10, 20}
    assert crossings[0]["longitude"] >= 1.0
    assert crossings[0]["pressure"] > 0.0


def test_model_cube_selects_spatial_cube_from_mixed_input():
    """Select named model and observation cubes from a mixed input."""
    from CSET.operators.tephigram import _model_cube, _observation_cube

    observation = iris.cube.Cube(
        np.array([0.01, 0.02]),
        long_name="specific_humidity",
        dim_coords_and_dims=[
            (iris.coords.DimCoord([0, 1], standard_name="time", units="hours"), 0)
        ],
    )
    observation.attributes["model_name"] = "Radiosonde"
    model = iris.cube.Cube(
        np.ones((2, 2, 2)),
        long_name="specific_humidity",
        dim_coords_and_dims=[
            (iris.coords.DimCoord([1, 2], long_name="model_level_number"), 0),
            (
                iris.coords.DimCoord(
                    [50.0, 51.0], standard_name="latitude", units="degrees"
                ),
                1,
            ),
            (
                iris.coords.DimCoord(
                    [1.0, 2.0], standard_name="longitude", units="degrees"
                ),
                2,
            ),
        ],
    )
    model.attributes["model_name"] = "Forecast"
    cubes = iris.cube.CubeList([observation, model])

    assert _model_cube(cubes) is model
    assert _model_cube(cubes, model_name="Forecast") is model
    assert _observation_cube(cubes) is observation
    assert (
        _model_cube(
            iris.cube.CubeList([observation]),
            model_name="Forecast",
            optional=True,
        )
        is None
    )
    profile = iris.cube.Cube(
        np.array([900.0]),
        standard_name="air_pressure",
        units="hPa",
    )
    profile.attributes["model_name"] = "Forecast"
    assert (
        _model_cube(
            iris.cube.CubeList([observation, profile]),
            model_name="Forecast",
            optional=True,
        )
        is profile
    )


def test_model_cube_prefers_explicit_temperature_representation():
    """Prefer pressure-level temperature when potential temperature is also present."""
    from CSET.operators.tephigram import _model_cube

    level = iris.coords.DimCoord([1, 2], long_name="model_level_number")
    latitude = iris.coords.DimCoord([50.0, 51.0], standard_name="latitude")
    longitude = iris.coords.DimCoord([1.0, 2.0], standard_name="longitude")
    dims = [(level, 0), (latitude, 1), (longitude, 2)]

    pressure_temperature = iris.cube.Cube(
        np.ones((2, 2, 2)),
        long_name="temperature_at_pressure_levels",
        units="K",
        dim_coords_and_dims=[(coord.copy(), dim) for coord, dim in dims],
    )
    potential_temperature = iris.cube.Cube(
        np.ones((2, 2, 2)),
        long_name="air_potential_temperature",
        units="K",
        dim_coords_and_dims=[(coord.copy(), dim) for coord, dim in dims],
    )
    pressure_temperature.attributes["model_name"] = "Forecast"
    potential_temperature.attributes["model_name"] = "Forecast"

    selected = _model_cube(
        iris.cube.CubeList([potential_temperature, pressure_temperature]),
        model_name="Forecast",
    )

    assert selected is pressure_temperature


def test_log_pressure_interpolation_without_extrapolation():
    """Interpolate in log pressure without extrapolation."""
    values = _log_pressure_interpolate(
        np.array([1000.0, 900.0, 800.0]),
        np.array([20.0, 10.0, 0.0]),
        np.array([950.0, 1100.0, 850.0]),
    )

    assert np.isfinite(values[0])
    assert np.isnan(values[1])
    assert np.isfinite(values[2])
    np.testing.assert_allclose(values[[0, 2]], [15.13164, 5.147144])


def test_nearest_grid_indices_change_as_latitude_changes():
    """Track changing latitudes to nearest model grid rows."""
    from CSET.operators.tephigram import _nearest_grid_indices

    latitudes = iris.coords.DimCoord(
        [50.0, 51.0, 52.0],
        standard_name="latitude",
        units="degrees",
    )
    longitudes = iris.coords.DimCoord(
        [1.0, 2.0, 3.0],
        standard_name="longitude",
        units="degrees",
    )
    cube = iris.cube.Cube(
        np.ones((3, 3)),
        dim_coords_and_dims=[
            (latitudes, 0),
            (longitudes, 1),
        ],
    )

    y_indices, x_indices, _, _ = _nearest_grid_indices(
        cube,
        np.array([50.1, 51.1, 52.1]),
        np.array([1.1, 1.1, 1.1]),
    )

    assert len(np.unique(y_indices)) == 3
    assert np.all(x_indices == 0)


@pytest.mark.parametrize(
    ("grid_longitudes", "observation_longitude", "expected_index"),
    [
        pytest.param(
            [-179.0, -178.0, 0.0, 1.0, 179.0],
            1.0,
            3,
            id="negative-convention",
        ),
        pytest.param(
            [350.0, 359.0, 360.0, 361.0],
            -1.0,
            1,
            id="positive-convention-dateline",
        ),
    ],
)
def test_nearest_grid_indices_normalize_longitude_conventions(
    grid_longitudes,
    observation_longitude,
    expected_index,
):
    """Normalize conventional and positive-only grid longitudes for collocation."""
    from CSET.operators.tephigram import _nearest_grid_indices

    latitude = iris.coords.DimCoord(
        [50.0, 51.0],
        standard_name="latitude",
        units="degrees",
    )
    longitude = iris.coords.DimCoord(
        grid_longitudes,
        standard_name="longitude",
        units="degrees",
    )
    cube = iris.cube.Cube(
        np.ones((2, len(grid_longitudes))),
        dim_coords_and_dims=[(latitude, 0), (longitude, 1)],
    )

    y_indices, x_indices, _, x_separation = _nearest_grid_indices(
        cube,
        np.array([50.1]),
        np.array([observation_longitude]),
    )

    np.testing.assert_array_equal(y_indices, [0])
    np.testing.assert_array_equal(x_indices, [expected_index])
    np.testing.assert_allclose(x_separation, [0.0])


def test_nearest_rotated_grid_indices_wrap_longitude_coordinates():
    """Compare transformed longitudes against wrapped model grid values."""
    import cartopy.crs as ccrs

    from CSET.operators.tephigram import _nearest_grid_indices

    grid = iris.coord_systems.RotatedGeogCS(38.8, 177.9)
    latitude = iris.coords.DimCoord(
        [-0.1, 0.0, 0.1],
        standard_name="grid_latitude",
        units="degrees",
        coord_system=grid,
    )
    longitude = iris.coords.DimCoord(
        [359.9, 360.0, 360.1],
        standard_name="grid_longitude",
        units="degrees",
        coord_system=grid,
    )
    cube = iris.cube.Cube(
        np.ones((3, 3)),
        dim_coords_and_dims=[(latitude, 0), (longitude, 1)],
    )
    model_longitude, model_latitude = ccrs.PlateCarree().transform_point(
        0.0,
        0.0,
        grid.as_cartopy_crs(),
    )

    y_indices, x_indices, _, _ = _nearest_grid_indices(
        cube,
        np.array([model_latitude]),
        np.array([model_longitude]),
    )

    np.testing.assert_array_equal(y_indices, [1])
    np.testing.assert_array_equal(x_indices, [1])


def test_nearest_grid_indices_rejects_curvilinear_coordinates():
    """Reject coordinate flattening that cannot produce grid-axis indices."""
    from CSET.operators.tephigram import _nearest_grid_indices

    latitude = iris.coords.AuxCoord(
        np.array([[50.0, 50.1], [51.0, 51.1]]),
        standard_name="latitude",
        units="degrees",
    )
    longitude = iris.coords.AuxCoord(
        np.array([[1.0, 2.0], [1.0, 2.0]]),
        standard_name="longitude",
        units="degrees",
    )
    cube = iris.cube.Cube(
        np.ones((2, 2)),
        aux_coords_and_dims=[(latitude, (0, 1)), (longitude, (0, 1))],
    )

    with pytest.raises(ValueError, match="1D coordinates"):
        _nearest_grid_indices(cube, np.array([51.1]), np.array([2.0]))


def test_cube_vertical_profile_extracts_coordinate_dimensions():
    """Extract a vertical profile across coordinate dimensions."""
    from CSET.operators.tephigram import _cube_vertical_profile

    time = iris.coords.DimCoord([0.0, 1.0], standard_name="time", units="hours")
    level = iris.coords.DimCoord([1000.0, 900.0], long_name="pressure", units="hPa")
    latitude = iris.coords.DimCoord(
        [50.0, 51.0], standard_name="latitude", units="degrees"
    )
    longitude = iris.coords.DimCoord(
        [1.0, 2.0], standard_name="longitude", units="degrees"
    )
    cube = iris.cube.Cube(
        np.array(
            [
                [[[20.0, 21.0], [10.0, 11.0]], [[19.0, 20.0], [9.0, 10.0]]],
                [[[18.0, 19.0], [8.0, 9.0]], [[17.0, 18.0], [7.0, 8.0]]],
            ]
        ),
        dim_coords_and_dims=[
            (time, 0),
            (level, 1),
            (latitude, 2),
            (longitude, 3),
        ],
    )

    profile = _cube_vertical_profile(cube, 1, 1, 0)

    assert profile.shape == (2,)


def test_nearest_grid_point_cube_slices_time_and_space_while_lazy():
    """Reduce a model cube before loading its profile data."""
    import datetime

    import dask.array as da

    from CSET.operators.tephigram import _nearest_grid_point_cube

    values = np.arange(2 * 3 * 3 * 4, dtype=float).reshape(2, 3, 3, 4)
    cube = iris.cube.Cube(
        da.from_array(values, chunks=(1, 3, 2, 2)),
        long_name="air_temperature",
        units="K",
        dim_coords_and_dims=[
            (
                iris.coords.DimCoord(
                    [0.0, 1.0],
                    standard_name="time",
                    units="hours since 2020-01-01 00:00:00",
                ),
                0,
            ),
            (
                iris.coords.DimCoord([1, 2, 3], long_name="model_level_number"),
                1,
            ),
            (
                iris.coords.DimCoord(
                    [50.0, 51.0, 52.0], standard_name="latitude", units="degrees"
                ),
                2,
            ),
            (
                iris.coords.DimCoord(
                    [1.0, 2.0, 3.0, 4.0],
                    standard_name="longitude",
                    units="degrees",
                ),
                3,
            ),
        ],
    )

    profile = _nearest_grid_point_cube(
        cube,
        latitude=51.8,
        longitude=2.2,
        launch_datetime=datetime.datetime(2020, 1, 1, 1),
    )

    assert profile.shape == (3,)
    assert cube.has_lazy_data()
    assert profile.has_lazy_data()
    np.testing.assert_array_equal(profile.data, values[1, :, 2, 1])
    assert cube.has_lazy_data()


def test_model_profile_levels_align_by_native_height():
    """Align Exner pressure to staggered model-wind levels by height."""
    from CSET.operators.tephigram import _align_model_profile_levels

    source = iris.cube.Cube(
        np.ones(3),
        dim_coords_and_dims=[
            (
                iris.coords.DimCoord(
                    [2.5, 11.0, 26.0],
                    long_name="level_height",
                    units="m",
                ),
                0,
            )
        ],
    )
    target = iris.cube.Cube(
        np.ones(2),
        dim_coords_and_dims=[
            (
                iris.coords.DimCoord(
                    [2.5, 11.0],
                    long_name="level_height",
                    units="m",
                ),
                0,
            )
        ],
    )

    np.testing.assert_allclose(
        _align_model_profile_levels(np.array([1000.0, 900.0, 800.0]), source, target),
        [1000.0, 900.0],
    )


def test_nontrajectory_tephigram_slices_model_fields_before_interpolation(
    tmp_working_dir, monkeypatch
):
    """Select model time and point before touching high-resolution fields."""
    from CSET.operators.tephigram import plot_tephigram

    def fail_interpolate(*args, **kwargs):
        raise AssertionError("model fields must be sliced before interpolation")

    monkeypatch.setattr(iris.cube.Cube, "interpolate", fail_interpolate)

    time = iris.coords.DimCoord(
        [0.0, 1.0],
        standard_name="time",
        units="hours since 2023-06-20 12:00:00",
    )
    level = iris.coords.DimCoord([1, 2], long_name="model_level_number")
    latitude = iris.coords.DimCoord(
        [50.0, 51.0], standard_name="latitude", units="degrees"
    )
    longitude = iris.coords.DimCoord(
        [1.0, 2.0], standard_name="longitude", units="degrees"
    )
    model_dims = [
        (time, 0),
        (level, 1),
        (latitude, 2),
        (longitude, 3),
    ]

    def model_cube(name, values, units):
        cube = iris.cube.Cube(
            np.asarray(values, dtype=float),
            long_name=name,
            units=units,
            dim_coords_and_dims=model_dims,
            attributes={"model_name": "Test model"},
        )
        return cube

    model_temperature = model_cube(
        "air_potential_temperature", np.full((2, 2, 2, 2), 280.0), "K"
    )
    model_exner = model_cube(
        "dimensionless_exner_function",
        np.broadcast_to(np.array([0.98, 0.90])[None, :, None, None], (2, 2, 2, 2)),
        "1",
    )
    model_humidity = model_cube(
        "specific_humidity",
        np.full((2, 2, 2, 2), 0.003),
        "kg kg-1",
    )
    model_eastward_wind = model_cube(
        "eastward_wind", np.full((2, 2, 2, 2), 3.0), "m s-1"
    )
    model_northward_wind = model_cube(
        "northward_wind", np.full((2, 2, 2, 2), 4.0), "m s-1"
    )

    pressure_time = iris.coords.DimCoord(
        [0.0],
        standard_name="time",
        units="hours since 2023-06-20 12:00:00",
    )
    pressure_level = iris.coords.DimCoord(
        [100000.0, 60000.0], long_name="obs_level", units="Pa"
    )
    observed_pressure = iris.cube.Cube(
        np.array([[100000.0, 60000.0]]),
        long_name="air_pressure",
        units="Pa",
        dim_coords_and_dims=[(pressure_time, 0), (pressure_level, 1)],
    )
    filename = tmp_working_dir / "sliced_model_tephigram.png"

    plot_tephigram(
        observed_pressure,
        np.array([20.0, 10.0]),
        np.array([15.0, 5.0]),
        model_temperature=model_temperature,
        model_exner=model_exner,
        model_specific_humidity=model_humidity,
        model_eastward_wind=model_eastward_wind,
        model_northward_wind=model_northward_wind,
        latitude=50.9,
        longitude=1.9,
        filename=str(filename),
    )

    assert filename.is_file() and filename.stat().st_size > 0


def test_trajectory_uses_collocated_exner_pressure_before_vertical_interpolation():
    """Use collocated Exner pressure for vertical interpolation."""
    from CSET.operators.tephigram import collocate_model_trajectory

    time = iris.coords.DimCoord(
        [0.0, 1.0],
        standard_name="time",
        units="hours since 1970-01-01 00:00:00",
    )
    level = iris.coords.DimCoord([1, 2], long_name="model_level_number")
    geog = iris.coord_systems.GeogCS(6371229.0)
    latitude = iris.coords.DimCoord(
        [52.0],
        standard_name="latitude",
        units="degrees",
        coord_system=geog,
    )
    longitude = iris.coords.DimCoord(
        [-0.5],
        standard_name="longitude",
        units="degrees",
        coord_system=geog,
    )
    dims = [(time, 0), (level, 1), (latitude, 2), (longitude, 3)]
    theta = iris.cube.Cube(
        np.array(
            [
                [[[300.0]], [[290.0]]],
                [[[300.0]], [[290.0]]],
            ]
        ),
        long_name="air_potential_temperature",
        units="K",
        dim_coords_and_dims=dims,
    )
    humidity = iris.cube.Cube(
        np.full((2, 2, 1, 1), 0.01),
        long_name="specific_humidity",
        units="1",
        dim_coords_and_dims=dims,
    )
    exner = iris.cube.Cube(
        np.array(
            [
                [[[1.0]], [[0.90]]],
                [[[0.98]], [[0.88]]],
            ]
        ),
        long_name="dimensionless_exner_function",
        units="1",
        dim_coords_and_dims=dims,
    )
    collocated_exner = np.array([0.99, 0.89])
    target_pressure = _exner_to_pressure_hpa(collocated_exner)[0]

    temperature_profile, dewpoint_profile, _ = collocate_model_trajectory(
        theta,
        humidity,
        exner,
        None,
        np.array([target_pressure]),
        np.array([52.0]),
        np.array([-0.5]),
        np.array([1800.0]),
    )

    expected_temperature = 300.0 * collocated_exner[0] - 273.15
    np.testing.assert_allclose(temperature_profile[0], expected_temperature)
    assert np.isfinite(dewpoint_profile[0])


def test_explicit_pressure_coordinate_profile_preserves_units():
    """Preserve units from an explicit pressure coordinate."""
    from CSET.operators.tephigram import _cube_model_profile_pressure

    pressure = iris.coords.DimCoord(
        [100000.0, 90000.0, 80000.0],
        long_name="pressure",
        units="Pa",
    )
    cube = iris.cube.Cube(
        np.ones((3, 2, 2)),
        dim_coords_and_dims=[
            (pressure, 0),
            (iris.coords.DimCoord([50.0, 51.0], standard_name="latitude"), 1),
            (iris.coords.DimCoord([1.0, 2.0], standard_name="longitude"), 2),
        ],
    )

    pressure_hpa = _cube_model_profile_pressure(cube, None)

    np.testing.assert_allclose(pressure_hpa, [1000.0, 900.0, 800.0])


def test_observation_time_cube_produces_absolute_seconds():
    """Convert observation time coordinates to absolute seconds."""
    from CSET.operators.tephigram import _observed_time_seconds

    time_coord = iris.coords.DimCoord(
        [0.0, 3600.0],
        standard_name="time",
        units="hours since 1970-01-01 00:00:00",
    )
    cube = iris.cube.Cube(
        np.ones(2),
        dim_coords_and_dims=[(time_coord, 0)],
    )

    seconds = _observed_time_seconds(cube)

    assert seconds.shape == (2,)
    assert np.all(np.isfinite(seconds))


def test_observation_time_cube_requires_time_coordinate():
    """A Cube without a time coordinate must not be treated as observation time."""
    from CSET.operators.tephigram import _observed_time_seconds

    pressure = iris.cube.Cube(
        np.array([1000.0, 900.0]),
        long_name="air_pressure",
        units="hPa",
    )

    with pytest.raises(ValueError, match="time coordinate"):
        _observed_time_seconds(pressure)


def test_trajectory_observation_time_accepts_and_requires_separate_sources():
    """Require trajectory time, accepting explicit or time-bearing inputs."""
    from CSET.operators.tephigram import _trajectory_observation_time

    with pytest.raises(ValueError, match="observation time"):
        _trajectory_observation_time(
            None,
            np.array([1000.0, 900.0]),
            np.array([50.0, 51.0]),
            np.array([1.0, 2.0]),
        )

    time = iris.coords.DimCoord(
        [0.0, 3600.0],
        standard_name="time",
        units="seconds since 1970-01-01 00:00:00",
    )
    time_cube = iris.cube.Cube(
        np.ones(2),
        dim_coords_and_dims=[(time, 0)],
    )
    pressure_cube = iris.cube.Cube(
        np.array([1000.0, 900.0]),
        long_name="air_pressure",
        units="hPa",
        dim_coords_and_dims=[(time, 0)],
    )
    time_array = np.array([0.0, 3600.0])

    assert (
        _trajectory_observation_time(
            time_cube,
            np.array([1000.0, 900.0]),
            np.array([50.0, 51.0]),
            np.array([1.0, 2.0]),
        )
        is time_cube
    )
    np.testing.assert_array_equal(
        _trajectory_observation_time(
            time_array,
            np.array([1000.0, 900.0]),
            np.array([50.0, 51.0]),
            np.array([1.0, 2.0]),
        ),
        time_array,
    )
    assert (
        _trajectory_observation_time(
            None,
            pressure_cube,
            np.array([50.0, 51.0]),
            np.array([1.0, 2.0]),
        )
        is pressure_cube
    )


def test_full_trajectory_collocation_changes_grid_and_pressure():
    """Collocate a trajectory across changing grid points."""
    from CSET.operators.tephigram import collocate_model_trajectory

    time = iris.coords.DimCoord([0.0, 3600.0], standard_name="time", units="hours")
    pressure = iris.coords.DimCoord([1000.0, 900.0], long_name="pressure", units="hPa")
    latitude = iris.coords.DimCoord(
        [50.0, 51.0], standard_name="latitude", units="degrees"
    )
    longitude = iris.coords.DimCoord(
        [1.0, 2.0], standard_name="longitude", units="degrees"
    )

    temperature = iris.cube.Cube(
        np.array(
            [
                [[[20.0, 21.0], [10.0, 11.0]], [[19.0, 20.0], [9.0, 10.0]]],
                [[[18.0, 19.0], [8.0, 9.0]], [[17.0, 18.0], [7.0, 8.0]]],
            ]
        ),
        units="K",
        dim_coords_and_dims=[(time, 0), (pressure, 1), (latitude, 2), (longitude, 3)],
    )
    humidity = iris.cube.Cube(
        np.array(
            [
                [[[0.010, 0.009], [0.008, 0.007]], [[0.010, 0.009], [0.008, 0.007]]],
                [[[0.010, 0.009], [0.008, 0.007]], [[0.010, 0.009], [0.008, 0.007]]],
            ]
        ),
        units="1",
        dim_coords_and_dims=[(time, 0), (pressure, 1), (latitude, 2), (longitude, 3)],
    )
    exner = iris.cube.Cube(
        np.array(
            [
                [[[1.0, 1.0], [0.9, 0.9]], [[1.0, 1.0], [0.9, 0.9]]],
                [[[1.0, 1.0], [0.9, 0.9]], [[1.0, 1.0], [0.9, 0.9]]],
            ]
        ),
        units="1",
        dim_coords_and_dims=[(time, 0), (pressure, 1), (latitude, 2), (longitude, 3)],
    )

    temperature_profile, dewpoint_profile, diagnostics = collocate_model_trajectory(
        temperature,
        humidity,
        exner,
        None,
        np.array([1000.0, 900.0]),
        np.array([50.1, 51.1]),
        np.array([1.1, 2.1]),
        np.array([0.0, 1800.0]),
    )

    assert len(temperature_profile) == 2
    assert len(dewpoint_profile) == 2
    np.testing.assert_array_equal(diagnostics["grid_y_indices"], [0, 1])
    np.testing.assert_array_equal(diagnostics["grid_x_indices"], [0, 1])
    assert np.all(np.isfinite(temperature_profile))
    assert np.all(np.isfinite(dewpoint_profile))


def test_trajectory_collocation_samples_model_winds_at_location_time_and_pressure(
    monkeypatch,
):
    """Collocate winds once per unique time/grid column."""
    from CSET.operators import tephigram

    extracted_columns = []
    cube_vertical_profile = tephigram._cube_vertical_profile

    def record_column(cube, time_index, y_index, x_index):
        extracted_columns.append((cube.name(), time_index, y_index, x_index))
        return cube_vertical_profile(cube, time_index, y_index, x_index)

    monkeypatch.setattr(tephigram, "_cube_vertical_profile", record_column)

    time = iris.coords.DimCoord(
        [0.0, 3600.0],
        standard_name="time",
        units="seconds since 1970-01-01 00:00:00",
    )
    pressure = iris.coords.DimCoord([1000.0, 900.0], long_name="pressure", units="hPa")
    latitude = iris.coords.DimCoord(
        [50.0, 51.0], standard_name="latitude", units="degrees"
    )
    longitude = iris.coords.DimCoord(
        [1.0, 2.0], standard_name="longitude", units="degrees"
    )
    dimensions = [
        (time, 0),
        (pressure, 1),
        (latitude, 2),
        (longitude, 3),
    ]
    shape = (2, 2, 2, 2)
    temperature = iris.cube.Cube(
        np.full(shape, 280.0),
        standard_name="air_temperature",
        units="K",
        dim_coords_and_dims=dimensions,
    )
    humidity = iris.cube.Cube(
        np.full(shape, 0.01),
        standard_name="specific_humidity",
        units="1",
        dim_coords_and_dims=[(coord.copy(), dim) for coord, dim in dimensions],
    )
    eastward = iris.cube.Cube(
        np.stack([np.full(shape[1:], 2.0), np.full(shape[1:], 4.0)]),
        standard_name="eastward_wind",
        units="m s-1",
        dim_coords_and_dims=[(coord.copy(), dim) for coord, dim in dimensions],
    )
    northward = iris.cube.Cube(
        np.full(shape, 4.0),
        standard_name="northward_wind",
        units="m s-1",
        dim_coords_and_dims=[(coord.copy(), dim) for coord, dim in dimensions],
    )

    _, _, diagnostics = tephigram.collocate_model_trajectory(
        temperature,
        humidity,
        None,
        None,
        np.array([950.0, 900.0]),
        np.array([50.1, 50.1]),
        np.array([1.1, 1.1]),
        np.array([1800.0, 1800.0]),
        eastward_wind_cube=eastward,
        northward_wind_cube=northward,
    )

    np.testing.assert_allclose(diagnostics["model_wind_eastward"], [3.0, 3.0])
    np.testing.assert_allclose(diagnostics["model_wind_northward"], [4.0, 4.0])
    assert len(extracted_columns) == len(set(extracted_columns))
    assert len(extracted_columns) == 8


def test_trajectory_rejects_small_absolute_wind_time_offset():
    """Reject wind coordinates offset from thermodynamic model times."""
    from CSET.operators.tephigram import collocate_model_trajectory

    time = iris.coords.DimCoord(
        [1_700_000_000.0],
        standard_name="time",
        units="seconds since 1970-01-01 00:00:00",
    )
    wind_time = iris.coords.DimCoord(
        [1_700_003_600.0],
        standard_name="time",
        units="seconds since 1970-01-01 00:00:00",
    )
    pressure = iris.coords.DimCoord([1000.0], long_name="pressure", units="hPa")
    latitude = iris.coords.DimCoord([50.0], standard_name="latitude", units="degrees")
    longitude = iris.coords.DimCoord([1.0], standard_name="longitude", units="degrees")
    dims = [(time, 0), (pressure, 1), (latitude, 2), (longitude, 3)]
    wind_dims = [
        (wind_time, 0),
        (pressure.copy(), 1),
        (latitude.copy(), 2),
        (longitude.copy(), 3),
    ]
    temperature = iris.cube.Cube(
        np.full((1, 1, 1, 1), 280.0),
        standard_name="air_temperature",
        units="K",
        dim_coords_and_dims=dims,
    )
    humidity = temperature.copy()
    humidity.rename("specific_humidity")
    humidity.units = "1"
    eastward = iris.cube.Cube(
        np.ones((1, 1, 1, 1)),
        standard_name="eastward_wind",
        units="m s-1",
        dim_coords_and_dims=wind_dims,
    )
    northward = eastward.copy()
    northward.rename("northward_wind")

    with pytest.raises(ValueError, match="time coordinates do not match"):
        collocate_model_trajectory(
            temperature,
            humidity,
            None,
            None,
            np.array([1000.0]),
            np.array([50.0]),
            np.array([1.0]),
            np.array([1_700_000_000.0]),
            eastward_wind_cube=eastward,
            northward_wind_cube=northward,
        )


def test_single_model_time_samples_entire_observed_trajectory():
    """Use a single model time throughout the observed ascent."""
    from CSET.operators.tephigram import (
        _cube_time_seconds,
        collocate_model_trajectory,
    )

    level = iris.coords.DimCoord([1, 2], long_name="model_level_number")
    latitude = iris.coords.DimCoord(
        [50.0, 51.0], standard_name="latitude", units="degrees"
    )
    longitude = iris.coords.DimCoord(
        [1.0, 2.0], standard_name="longitude", units="degrees"
    )
    time_scalar = iris.coords.AuxCoord(
        468684.0,
        standard_name="time",
        units="hours since 1970-01-01 00:00:00",
    )

    theta = iris.cube.Cube(
        np.array(
            [
                [[300.0, 301.0], [302.0, 303.0]],
                [[290.0, 291.0], [292.0, 293.0]],
            ]
        ),
        long_name="air_potential_temperature",
        units="K",
        dim_coords_and_dims=[(level, 0), (latitude, 1), (longitude, 2)],
        aux_coords_and_dims=[(time_scalar, ())],
    )
    humidity = iris.cube.Cube(
        np.full((2, 2, 2), 0.01),
        long_name="specific_humidity",
        units="1",
        dim_coords_and_dims=[
            (level.copy(), 0),
            (latitude.copy(), 1),
            (longitude.copy(), 2),
        ],
        aux_coords_and_dims=[(time_scalar.copy(), ())],
    )
    exner = iris.cube.Cube(
        np.array(
            [
                [[1.0, 1.0], [1.0, 1.0]],
                [[0.9, 0.9], [0.9, 0.9]],
            ]
        ),
        long_name="dimensionless_exner_function",
        units="1",
        dim_coords_and_dims=[
            (level.copy(), 0),
            (latitude.copy(), 1),
            (longitude.copy(), 2),
        ],
        aux_coords_and_dims=[(time_scalar.copy(), ())],
    )
    model_pressure = _exner_to_pressure_hpa([1.0, 0.9])
    model_time = _cube_time_seconds(theta)[0]

    temperature, dewpoint, diagnostics = collocate_model_trajectory(
        theta,
        humidity,
        exner,
        None,
        np.array([model_pressure[0], model_pressure[1]]),
        np.array([50.1, 51.1]),
        np.array([1.1, 2.1]),
        np.array([model_time + 1, model_time + 7200]),
    )

    assert np.all(np.isfinite(temperature))
    assert np.all(np.isfinite(dewpoint))
    assert diagnostics["out_of_range_count"] == 0
    np.testing.assert_array_equal(diagnostics["grid_y_indices"], [0, 1])
    np.testing.assert_array_equal(diagnostics["grid_x_indices"], [0, 1])
    assert diagnostics["clamped_time_count"] == 0


def test_trajectory_clamps_pre_model_times_to_first_model_state(monkeypatch):
    """Use the first model state at earlier observation locations."""
    from CSET.operators import tephigram

    extracted_times = []
    original = tephigram._cube_vertical_profile

    def record_time(cube, time_index, y_index, x_index):
        extracted_times.append(time_index)
        return original(cube, time_index, y_index, x_index)

    monkeypatch.setattr(tephigram, "_cube_vertical_profile", record_time)
    time = iris.coords.DimCoord(
        [3600.0, 7200.0],
        standard_name="time",
        units="seconds since 1970-01-01 00:00:00",
    )
    pressure = iris.coords.DimCoord([1000.0, 900.0], long_name="pressure", units="hPa")
    latitude = iris.coords.DimCoord([50.0], standard_name="latitude", units="degrees")
    longitude = iris.coords.DimCoord([1.0], standard_name="longitude", units="degrees")
    dims = [(time, 0), (pressure, 1), (latitude, 2), (longitude, 3)]
    temperature = iris.cube.Cube(
        np.full((2, 2, 1, 1), 280.0),
        standard_name="air_temperature",
        units="K",
        dim_coords_and_dims=dims,
    )
    humidity = iris.cube.Cube(
        np.full((2, 2, 1, 1), 0.01),
        standard_name="specific_humidity",
        units="1",
        dim_coords_and_dims=[(coord.copy(), dim) for coord, dim in dims],
    )

    values, _, diagnostics = tephigram.collocate_model_trajectory(
        temperature,
        humidity,
        None,
        None,
        np.array([950.0]),
        np.array([50.0]),
        np.array([1.0]),
        np.array([0.0]),
    )

    assert np.isfinite(values[0])
    assert diagnostics["clamped_time_count"] == 1
    assert diagnostics["out_of_range_count"] == 0
    assert extracted_times and max(extracted_times) == 0


def test_trajectory_accepts_relative_humidity_without_specific_humidity():
    """Derive trajectory dewpoint from a relative-humidity model fallback."""
    from CSET.operators.tephigram import collocate_model_trajectory

    pressure = iris.coords.DimCoord([1000.0, 900.0], long_name="pressure", units="hPa")
    latitude = iris.coords.DimCoord([50.0], standard_name="latitude", units="degrees")
    longitude = iris.coords.DimCoord([1.0], standard_name="longitude", units="degrees")
    dims = [(pressure, 0), (latitude, 1), (longitude, 2)]
    temperature = iris.cube.Cube(
        np.full((2, 1, 1), 293.15),
        standard_name="air_temperature",
        units="K",
        dim_coords_and_dims=dims,
    )
    humidity = iris.cube.Cube(
        np.full((2, 1, 1), 50.0),
        standard_name="relative_humidity",
        units="%",
        dim_coords_and_dims=[(coord.copy(), dim) for coord, dim in dims],
    )

    _, dewpoint, _ = collocate_model_trajectory(
        temperature,
        None,
        None,
        None,
        np.array([950.0]),
        np.array([50.0]),
        np.array([1.0]),
        np.array([0.0]),
        relative_humidity_cube=humidity,
    )

    assert np.isfinite(dewpoint[0])


def test_trajectory_following_requires_position_inputs():
    """Require position inputs for trajectory following."""
    with pytest.raises(ValueError, match="(?i)trajectory-following"):
        plot_tephigram(
            np.array([1000.0, 900.0]),
            np.array([20.0, 10.0]),
            np.array([15.0, 5.0]),
            trajectory_following=True,
        )
