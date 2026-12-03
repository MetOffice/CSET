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
"""Operators for identifying and tracking features."""

import logging
import os

import iris
import iris.coords
import iris.cube
import iris.util
import matplotlib.pyplot as plt
import numpy as np
import simpletrack.analysis as st_analysis
from simpletrack.filter import InitFilter, NonInteractionFilter
from simpletrack.frame import Timeline
from simpletrack.track import Tracker

from CSET._common import iter_maybe

logger = logging.getLogger(__name__)


def track(
    cube: iris.cube.Cube,
    threshold: float,
    under_threshold: bool = False,
    min_size: int = 4,
    retain_lifetime_on_split: bool = True,
    tracking_nbhood: int = 5,
    overlap_threshold: float = 0.3,
    save_data: bool = False,
    _return_timeline: bool = False,
) -> iris.cube.CubeList | tuple[iris.cube.CubeList, Timeline]:
    """Track features between subsequent timesteps.

    Parameters
    ----------
    cube: iris.cube.Cube
        The cube to identify features in. The cube must be 3D and contain a time coordinate
    threshold: float
        The threshold value for feature detection.
    under_threshold: bool, optional
        If set to True, features are identified where the data is below the threshold.
        If set to False, features are identified where the data is above the threshold.
        Default is False.
    min_size: int, optional
        The minimum number of contiguous grid points required for a feature to be tracked.
        Default is 4.
    retain_lifetime_on_split: bool, optional
        If set to True, the lifetime of a feature is retained when it splits into
        multiple features. If set to False, the lifetime is reset when a feature splits.
        Default is True.
    tracking_nbhood: int, optional
        The size of the neighbourhood used for tracking features between timesteps.
        This dictates the maximum pixel radius from a feature centroid at which new features could
        reasonably be spawned.
        Default is 5.
    overlap_threshold: float, optional
        The minimum overlap required between features in consecutive timesteps for
        them to be considered the same feature.
        Default is 0.3.
    save_data: bool, optional
        If set to True, all tracking data is saved to disk for further analysis (including csv
        and txt files containing feature properties that are not returned in output cubes).
        Default is False.
    _return_timeline: bool, optional
        If set to True, the Simple-Track Timeline object is returned in
        addition to the output cubes. This is useful for other operators, not usually useful
        for end users.
        Default is False.

    Returns
    -------
    tracking_cubes: iris.cube.CubeList
        A list of iris cubes containing tracking data, including feature ID, lifetime,
        and locations of initiating features.

    Notes
    -----
    This operator uses the Simple-Track package to track features between timesteps. Simple-Track is a
    data-agnostic, threshold-based object tracking algorithm for 2D data. Features are tracked between
    consecutive frames of data by projecting feature fields onto common timeframes and matching
    between them based on the degree of overlap. Matched features retain the same identification
    between all tracked fields, while new features are assigned a unique label.
    Thus, Simple-Track compiles comprehensive information about feature merging, splitting, accretion,
    initiation and dissipation.

    Currently outputs three cubes containing the following data:
        "feature_id":
            A 2D field containing the unique label assigned to each feature, which is retained
            if the feature is tracked across multiple timesteps. This cube can be used as a mask
            to identify the location of the tracked feature throughout the evaluation period.
        "feature_lifetime":
            A 2D field containing the lifetime of each feature in terms of the number of
            timesteps it has been tracked for. This cube can be used to distinguish between
            mature and fresh features.
        "feature_init":
            A 2D binary field indicating the location of newly initiated features at each timestep.
            These features are identified as having a lifetime of 1 AND have initiated sufficiently
            far from other, existing features that they are not considered to have spawned from them.

    Links
    ----------
    .. https://github.com/ParaChute-UK/simple-track

    Examples
    --------
    >>> tracking_cubes = feature.track(threshold=2)
    >>> lifetime_cube = tracking_cubes.extract_cube("feature_lifetime")
    # Plot the final timestep of lifetime cube. This will show
    # the lifetime of features that have been tracked for multiple previous
    # timesteps, as well as new features that have just been initiated.
    >>> iplt.pcolormesh(lifetime_cube[-1,:,:],cmap=mpl.cm.bwr)
    >>> plt.gca().coastlines('10m')
    >>> plt.clim(-5,5)
    >>> plt.colorbar()
    >>> plt.show()

    """
    # Setup config
    tracker_config = {
        "FEATURE": {
            "threshold": threshold,
            "under_threshold": under_threshold,
            "min_size": min_size,
        },
        "TRACKING": {
            "retain_lifetime_on_split": retain_lifetime_on_split,
            "overlap_nbhood": tracking_nbhood,
            "overlap_threshold": overlap_threshold,
        },
        "OUTPUT": {
            "save_data": save_data,
            "experiment_name": "feature_tracking",
            "path": f"{os.getcwd()}/tracking_data",
        },
    }
    logger.debug(f"Tracker config: {tracker_config}")

    # Get cube data into a dict to pass to Tracker
    times = cube.coord("time").points
    time_units = cube.coord("time").units
    times_dt = [time_units.num2pydate(t) for t in times]
    cube_dict = {
        time: cube_slice.data
        for time, cube_slice in zip(times_dt, cube.slices_over("time"), strict=True)
    }

    # Run tracking, returning Timeline object
    timeline = Tracker(tracker_config).run(cube_dict)
    logger.debug("Tracking completed")

    # Use input cube as template to make returned cube
    # By iterating over all cube times, this will ensure all data is present
    # If a Frame at the given time is not contained in the timeline, error is raised
    output_type_and_methods = {
        "lifetime": {
            "getter": "lifetime_field",
            "cube_name": "feature_lifetime",
        },
        "feature": {
            "getter": "feature_field",
            "cube_name": "feature_id",
        },
        "init": {
            "getter": "get_init_field",
            "cube_name": "feature_init",
        },
    }

    tracking_cubelist = iris.cube.CubeList()
    for output_type in output_type_and_methods:
        tracking_data = []
        for time in times_dt:
            frame = timeline.get_frame(time)
            getter = getattr(frame, output_type_and_methods[output_type]["getter"])
            if callable(getter):
                tracking_data.append(getter())
            else:
                tracking_data.append(getter)

        # Convert to numpy arrays
        tracking_data = np.stack(tracking_data, axis=0)

        # Create cubes
        tracking_cube = cube.copy(data=tracking_data)
        tracking_cube.long_name = output_type_and_methods[output_type]["cube_name"]
        tracking_cube.standard_name = None
        tracking_cube.var_name = None
        tracking_cube.units = "1"
        # Add maximum value of the data to the cube attributes for use in colormap scaling
        tracking_cube.attributes["max_value"] = np.ma.max(tracking_data)
        tracking_cubelist.append(tracking_cube)

    if _return_timeline:
        return tracking_cubelist, timeline
    return tracking_cubelist


def cell_stats(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    threshold: float | list[float],
    under_threshold: bool = False,
    min_size: int = 4,
    save_data: bool = False,
):
    """Identify features in each timestep and output statistics.

    Parameters
    ----------
    cubes: iris.cube.Cube | iris.cube.CubeList
        An iris cube (single model) or cubelist (multiple models) containing 2D data to be
        analysed. Cube must have horizontal coordinates on a regular grid.
        The cube must also have a time coordinate, which is used to identify features in
        each timestep.
    threshold: float
        The threshold value for feature detection.
    under_threshold: bool, optional
        If set to True, features are identified where the data is below the threshold.
        If set to False, features are identified where the data is above the threshold.
        Default is False.
    min_size: int, optional
        The minimum number of contiguous grid points required for a feature to be tracked.
        Default is 4.
    save_data: bool, optional
        If set to True, all tracking data is saved to disk for further analysis (including csv
        and txt files containing feature properties that are not returned in output cubes).
        Default is False.

    Returns
    -------
    cell_stats_cubelist: iris.cube.CubeList
        An iris CubeList containing "feature_size", "feature_effective_diameter", "feature_mean",
        and "feature_max" cubes.

    Notes
    -----
    This operator uses the Simple-Track package with tracking disabled to identify features
    in each timestep and compile cell statistics. Outputs cubes containing feature size (number
    of grid points), effective diameter (in km), mean value within features, and maximum
    value within features.

    Links
    ----------
    .. https://github.com/ParaChute-UK/simple-track

    Examples
    --------
    >>> cell_stats_cubes = feature.cell_stats(threshold=2)
    >>> feature_size_cube = cell_stats_cubes.extract_cube("feature_size")
    >>> plt.hist(feature_size_cube[-1])
    >>> plt.show()

    """
    # Check inputs
    cubes = iter_maybe(cubes)

    # Require inputs to have a uniform grid
    for cube in cubes:
        _check_uniform_grid(cube)

    # Setup containing cube list
    cell_stats_cubelist = iris.cube.CubeList()

    # Run tracking on all input data
    for cube in cubes:
        model_name = cube.attributes.get("model_name", None)
        # Setup config
        tracker_config = {
            "FEATURE": {
                "threshold": threshold,
                "under_threshold": under_threshold,
                "min_size": min_size,
            },
            "OUTPUT": {
                "save_data": save_data,
                "experiment_name": "feature_tracking",
                "path": f"{os.getcwd()}/{model_name}/cell-stats_data",
                "skip_tracking": True,
            },
        }
        logger.debug(f"Tracker config: {tracker_config}")

        # Get cube data into a dict to pass to Tracker
        times = cube.coord("time").points
        time_units = cube.coord("time").units
        times_dt = [time_units.num2pydate(t) for t in times]
        cube_dict = {
            time: cube_slice.data
            for time, cube_slice in zip(times_dt, cube.slices_over("time"), strict=True)
        }

        # Run tracking, returning Timeline object
        timeline = Tracker(tracker_config).run(cube_dict)
        logger.debug(f"Tracking completed for {model_name}")

        # Get feature data from each frame of data
        size_data, mean_data, max_data = _get_cell_stats_arrays_from_timeline(
            timeline=timeline, expected_frame_times=times_dt
        )

        # Get effective diameter from feature size, using horizontal coordinate of input cube to estimate grid spacing
        effective_diameter_data, grid_spacing = (
            _get_effective_diameter_from_feature_size(
                size_data=size_data, cube_with_hzntl_coord=cube
            )
        )

        # Add grid_spacing as an attribute to the template_cube, so it is copied to
        # output cubes in following function
        cube.attributes["grid_spacing"] = grid_spacing

        # Set output cube properties
        cube_properties = {
            "feature_size": {
                "data": size_data,
                "long_name": "feature_size",
                "units": 1,
            },
            "feature_mean": {
                "data": mean_data,
                "long_name": "feature_mean",
                "units": cube.units,
            },
            "feature_max": {
                "data": max_data,
                "long_name": "feature_max",
                "units": cube.units,
            },
            "feature_effective_diameter": {
                "data": effective_diameter_data,
                "long_name": "feature_effective_diameter",
                "units": "km",
            },
        }

        # Create cubes, add to existing cubelist
        cell_stats_cubelist.extend(
            _add_cell_stats_data_to_cubes(
                data_and_metadata_dict=cube_properties, template_cube=cube
            )
        )

    return cell_stats_cubelist


def plot_feature_aggregate_phase_space(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    x_axis: str = "get_size",
    y_axis: str = "mean",
    new_features_only: bool = True,
    feature_aggregate: str = "mean",
    lifetime_window: int = 10,
    **tracking_kwargs,
):
    """Test docstring."""
    # TODO: make plot produce different colour for different inputs
    # TODO: support list input for lifetime_window (e.g., to account for different timesteps in models or radar)
    fig, ax = plt.subplots(figsize=(8, 8))

    if isinstance(cubes, iris.cube.Cube):
        cubes = [cubes]

    # Setup filters for new features only if requested
    if new_features_only:
        init_filter = InitFilter(boundary_buffer=10)
        non_interaction_filter = NonInteractionFilter(lifetime_window=lifetime_window)

    for cube in cubes:
        # First, run tracking on cubes to get Timeline object
        __, timeline = track(cube, _return_timeline=True, **tracking_kwargs)

        # Restrict to new feature only using sequence of filters
        if new_features_only:
            timeline = init_filter.apply(timeline)
            timeline = non_interaction_filter.apply(timeline)

        # Simple-Track function handles most of the plotting
        st_analysis.plot_lifetime_phase_space(
            timeline=timeline,
            x_property=x_axis,
            y_property=y_axis,
            feature_aggregate=feature_aggregate,
            lifetime_window=lifetime_window,
            axis=ax,
        )

    ax.legend()
    plt.savefig(f"feature_aggregate_phase_space_{x_axis}_{y_axis}.png", dpi=300)


def plot_feature_distributions(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    property: str = "get_size",
    bins: int = "default",
    normalise: bool = True,
    **tracking_kwargs,
):
    """Test docstring."""
    # TODO: get labels from input cube names
    fig, ax = plt.subplots(figsize=(10, 8))

    if bins == "default":
        # TODO: Hardcode for now, in future, limit maximum to max within all timelines
        bins = np.array(
            [0, 10, 25, 50, 100, 200, 400, 800, 1600, 3200, 6400, 12800, 25600]
        )

    if isinstance(cubes, iris.cube.Cube):
        cubes = [cubes]

    timelines = []
    for cube in cubes:
        # First, run tracking on cubes to get Timeline object
        __, timeline = track(cube, _return_timeline=True, **tracking_kwargs)
        timelines.append(timeline)

    # Simple-Track function handles most of the plotting
    st_analysis.plot_feature_distributions(
        timeline=timelines,
        feature_property=property,
        bins=bins,
        normalise=normalise,
        axis=ax,
    )

    plt.savefig(f"feature_distributions_{property}.png", dpi=300)


def _check_uniform_grid(cube: iris.cube.Cube) -> bool:
    """Check that the input cube has approximately uniform horizontal grid spacing.

    Prints warning if cube does not have uniform grid.

    Parameters
    ----------
    cube: iris.cube.Cube
        An iris cube containing horizontal coordinates.

    Returns
    -------
    bool
        True if the cube has a uniform grid, False otherwise.

    Raises
    ------
    ValueError
        If the input cube does not have a uniform grid.
    """
    hzntl_coords = [
        coord
        for coord in cube.coords()
        if iris.util.guess_coord_axis(coord) in ["X", "Y"]
    ]

    for coord in hzntl_coords:
        if not iris.util.is_regular(coord):
            warning_msg = (
                f"Horizontal coordinate {coord} is not regular. "
                "Feature statistics calculation may be inaccurate."
            )
            logger.warning(warning_msg)
            print(warning_msg)
            return False
    return True


def _get_cell_stats_arrays_from_timeline(
    timeline: Timeline, expected_frame_times: list
) -> list[np.ndarray]:
    """Extract cell statistics data from a Simple-Track Timeline object.

    Parameters
    ----------
    timeline: Timeline
        A Simple-Track Timeline object containing tracked features.

    expected_frame_times: list
        A list of expected frame times to extract data for.

    Returns
    -------
    size_data: np.ndarray
        A numpy array containing the size of each feature in grid points.
    mean_data: np.ndarray
        A numpy array containing the mean value of each feature.
    max_data: np.ndarray
        A numpy array containing the maximum value of each feature.
    """
    size_data, mean_data, max_data = [], [], []
    number_of_features = []
    for time in expected_frame_times:
        frame = timeline.get_frame(time)
        features = frame.features
        size_data.append([feature.get_size() for feature in features.values()])
        mean_data.append([feature.mean for feature in features.values()])
        max_data.append([feature.max for feature in features.values()])
        number_of_features.append(len(features))

    # Pad data with NaNs to create arrays of consistent shape (max number of features across
    # all timesteps)
    arr_size = max(number_of_features)

    # Size data is integer, but we need to pad with NaNs (which is a float), so fill
    # with invalid value first
    size_data = np.array(
        [
            np.pad(sizes, (0, arr_size - len(sizes)), constant_values=-100)
            for sizes in size_data
        ],
        dtype=float,
    )
    size_data[size_data == -100] = np.nan

    # Mean and max data are already float, so can be padded with NaNs directly.
    mean_data = np.array(
        [
            np.pad(means, (0, arr_size - len(means)), constant_values=np.nan)
            for means in mean_data
        ]
    )
    max_data = np.array(
        [
            np.pad(maxs, (0, arr_size - len(maxs)), constant_values=np.nan)
            for maxs in max_data
        ]
    )

    return size_data, mean_data, max_data


def _get_effective_diameter_from_feature_size(
    size_data: np.ndarray, cube_with_hzntl_coord: iris.cube.Cube
) -> np.ndarray:
    """Convert feature size in grid points to effective diameter in km.

    Parameters
    ----------
    size_data: np.ndarray
        An array containing "feature_size" data, in units of grid points.
    cube_with_hzntl_coord: iris.cube.Cube
        An iris cube containing a horizontal coordinate, which is used to
        estimate the grid spacing for the effective radius calculation.

    Returns
    -------
    effective_diameters_data: np.ndarray
        An array containing "feature_effective_diameter" data, in units of km.

    grid_spacing: float
        The estimated grid spacing in m, calculated from the horizontal coordinate of the input cube.

    Notes
    -----
    This function assumes that the input cube has a horizontal coordinate system that is regular and
    that the grid spacing can be estimated from the horizontal coordinates. The effective diameter is
    calculated as the diameter of a circle with the same area as the feature size in grid points.

    """
    # Guess coord representing horizontal grid (choose first available)
    try:
        hzntl_coord = next(
            iter(
                [
                    coord
                    for coord in cube_with_hzntl_coord.coords()
                    if iris.util.guess_coord_axis(coord) in ["X", "Y"]
                ]
            )
        )
    except StopIteration:
        raise ValueError(
            "No horizontal coordinate found in input cube. "
            "Cannot calculate effective diameter."
        ) from None

    logger.debug(f"Attempting to convert to effective diameter using {hzntl_coord}")

    # Check coordinate is regular, but only warn if not, this is a naive estimate
    # and will be inaccurate for irregular grids
    # Additionally, the current function only checks for regularity in one horizontal
    # coordinate. Again, this is a bit of naive estimate.
    if not iris.util.is_regular(hzntl_coord):
        logger.warning(
            f"Horizontal coordinate {hzntl_coord} is not regular. "
            "Effective diameter calculation may be inaccurate."
        )

    # Get grid spacing in native coord units (degrees, m, km etc)
    grid_spacing = iris.util.regular_step(hzntl_coord)

    if hzntl_coord.units == "m":
        grid_spacing = grid_spacing / 1000  # Convert to km

    # If grid spacing is in degrees, convert to km using approximate conversion factor
    if hzntl_coord.units == "degrees":
        # Get latitude for better conversion to km
        lat_coords = [
            coord
            for coord in cube_with_hzntl_coord.coords()
            if iris.util.guess_coord_axis(coord) in ["Y"]
        ]
        for coord in lat_coords:
            if coord.units == "degrees":
                lat_coord_for_conversion = coord
            else:
                lat_coord_for_conversion = None

        # Calculate conversion factor using latitude correction if available,
        # otherwise use naive 111 km per degree conversion
        if lat_coord_for_conversion is not None:
            mean_latitude = np.mean(lat_coord_for_conversion.points)
        else:
            logger.warning(
                "No latitude coordinate found for conversion to km. "
                "Using naive conversion factor of 111 km per degree."
            )
            mean_latitude = 0
        grid_spacing = grid_spacing * 111 * np.cos(np.radians(mean_latitude))

    effective_diameter_data = np.sqrt(size_data * grid_spacing**2 / np.pi) * 2
    return effective_diameter_data, grid_spacing


def _add_cell_stats_data_to_cubes(
    data_and_metadata_dict: dict, template_cube: iris.cube.Cube
) -> iris.cube.CubeList:
    """Add data to cubes, using template cube for metadata.

    Parameters
    ----------
    data_and_metadata_dict: dict
        A dictionary containing data and metadata for each cube to be created.
        The keys are the long names of the cubes, and the values are dictionaries
        containing the data and units for each cube.

    template_cube: iris.cube.Cube
        An iris cube to use as a template for the new cubes. The new cubes will
        have the same attributes as the template cube.

    Returns
    -------
    cubelist: iris.cube.CubeList
        A list of iris cubes containing the added data.

    """
    cubelist = iris.cube.CubeList()

    # Construct coordinates for new cubes
    time_coord = template_cube.coord("time").copy()
    # To construct feature coordinate, look at the size of dimension 1 for each data
    arr_size = max(
        [data_and_metadata_dict[cb]["data"].shape[1] for cb in data_and_metadata_dict]
    )
    feature_coord = iris.coords.DimCoord(
        np.arange(arr_size),
        long_name="feature_number",
        var_name="feature_number",
        units="1",
    )
    coords = [time_coord, feature_coord]
    coords_and_dims = [(coord, i) for i, coord in enumerate(coords)]

    # Get list of coords to copy from input cube to output cubes
    copyable_coord_names = [
        "realization",
        "hour",
        "forecast_period",
        "forecast_reference_time",
        "model_name",
        "cset_comparison_base",
    ]
    input_cube_coord_names = []
    for coord in template_cube.coords():
        input_cube_coord_names.append(coord.standard_name)
        input_cube_coord_names.append(coord.long_name)

    coords_to_copy = [
        coord_name
        for coord_name in copyable_coord_names
        if coord_name in input_cube_coord_names
    ]

    # Populate cubelist
    for cb_props in data_and_metadata_dict.values():
        cell_stats_cube = iris.cube.Cube(
            data=cb_props["data"],
            long_name=cb_props["long_name"],
            units=cb_props["units"],
            dim_coords_and_dims=coords_and_dims,
        )
        # Add other metadata from input cube
        for coord_name in coords_to_copy:
            coord = template_cube.coord(coord_name).copy()
            # Check if this coord represents a dimension of data
            dims = template_cube.coord_dims(coord)
            if len(dims) > 0:
                cell_stats_cube.add_aux_coord(coord, dims)
            else:
                cell_stats_cube.add_aux_coord(coord)

        # Copy over attributes
        cell_stats_cube.attributes = template_cube.attributes

        # Add to cubelist
        cubelist.append(cell_stats_cube)

    return cubelist
