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

"""Operators to compute statistical significance."""

import iris
import numpy as np
from iris.cube import Cube, CubeList

from CSET.operators._utils import split_base_and_other


def bootstrap_significance_mean_difference(
    cubes: CubeList,
    lower_percentile: float = 2.5,
    upper_percentile: float = 97.5,
    n_bootstrap: int = 10000,
    seed: int | None = None,
    return_intervals: bool = False,
) -> CubeList | tuple[CubeList, CubeList, CubeList, CubeList]:
    """
    Bootstrap significance test of the mean difference between models.

    Tests across forecast_reference_time, and test whether it is significantly different
    to zero. Can handle multiple models to be compared against the base model. The resampling
    is bootstrapped with replacement. If multiple models, then the same approach will be taken
    for each pair of base model and test model.

    The operator does the following;

    - Separate out the base model and the other model(s).
    For each model;
    - Difference is calculated for all dimensions between the cubes.
    - Bootstrapping with replacement occurs on the dimension forecast_reference_time, maintaining
      structural consistency with the arrays.
    - The mean and confidence intervals are derivered from the resampled differences.
    - A significance bool of the same shape (minus forecast_reference_time dimension) is returned
      if the confidence intervals do not overlap zero.

    Parameters
    ----------
    cubes: CubeList
        Containing both base cube and multiple other cubes, where cset_comparison_base
        will be used to split the cubes and repeat the bootstrap.

    lower_percentile : float
        Lower confidence interval percentile. Defaults to the 5th percentile.

    upper_percentile : float
        Upper confidence interval percentile. Defaults to the 97.5th percentile.

    n_bootstrap : int
        Number of bootstrap resamples. Defaults to 10000.

    seed : int, optional
        Random seed, for reproducing results (used for testing)

    return_intervals : bool, optional
        If True also return lower, upper and mean cubes.

    Returns
    -------
    sig_cube : CubeList
        Boolean significance mask list of cubes for each model.

    sig_vals : tuple[CubeList, CubeList, CubeList, CubeList]
        if return_intervals is True.
        tuple containing:
            sig_cubes: CubeList,
                Boolean significance list of cubes for each model.
            lowerint_cubes,: CubeList,
                The values of the lower percentiles.
            upperint_cubes: CubeList,
                The values of the upper percentiles.
            mean_cubes: CubeList,
                The mean values.
    """
    # Split out model base and test cube.
    base_cube, other_cubes = split_base_and_other(cubes)

    sig_cubes = CubeList()
    if return_intervals:
        lowerint_cubes = CubeList()
        upperint_cubes = CubeList()
        mean_cubes = CubeList()

    # Generate seed for reproducibility
    rng = np.random.default_rng(seed)

    # Check for silly vals.
    if not (0 <= lower_percentile < upper_percentile <= 100):
        raise ValueError(
            f"Percentiles must satisfy 0 <= lower_percentile < upper_percentile <= 100. Received lower percentile of {lower_percentile} and upper percentile of {upper_percentile}"
        )

    # Iterate over all test cubes
    for test_cube in other_cubes:
        # Defensive checks to ensure same shape.
        if base_cube.shape != test_cube.shape:
            raise ValueError(
                f"Input cubes must have identical shapes. Base cube is {base_cube.shape} and test cube is {test_cube.shape}"
            )

        # Check there is a forecast_reference_time present as a coord_dim.
        try:
            frt_dim = test_cube.coord_dims("forecast_reference_time")[0]
        except IndexError as err:
            raise iris.exceptions.CoordinateNotFoundError(
                "Input cubes must contain a 'forecast_reference_time' coordinate."
            ) from err

        # Can't do a significance test if the dimension size is less than 2 (would
        # be continually resampling the same forecast).
        if test_cube.shape[frt_dim] < 2:
            raise ValueError("Need at least two forecast_reference_times.")

        # Compute differences between the two models for all points.
        delta = test_cube.data - base_cube.data

        # Ensure that forecast_reference_time is the lead dimension.
        delta = np.moveaxis(
            delta,
            frt_dim,
            0,
        )

        # Bootstrap indices. We know delta is order frt first, so we can use that to
        # find the size of the array.
        indices = rng.integers(
            0,
            delta.shape[0],
            size=(n_bootstrap, delta.shape[0]),
        )

        # Shape (n_bootstrap, n_frt, ...)
        resampled = delta[indices]

        # Shape:
        # (n_bootstrap, ...)
        bootstrap_means = np.mean(
            resampled,
            axis=1,
        )

        # Compute lower, upper percentiles and mean differences.
        lower_ci = np.percentile(
            bootstrap_means,
            lower_percentile,
            axis=0,
        )

        upper_ci = np.percentile(
            bootstrap_means,
            upper_percentile,
            axis=0,
        )

        mean_diff = np.mean(
            delta,
            axis=0,
        )

        # Significant if lower confidence interval greater than 0 and upper confidence interval less than zero.
        # i.e. zero cannot lie within the confidence interval.
        significance = (lower_ci > 0) | (upper_ci < 0)

        # Extract all other coordinates other than the frt dim and reconstruct a
        # cube to store significance data in.
        dim_coords_and_dims = []

        # For each dim coord index, calculate where corodinate should live
        # after removing forecast reference time.
        for coord in test_cube.dim_coords:
            dim = test_cube.coord_dims(coord)[0]

            if dim == frt_dim:
                continue

            new_dim = dim if dim < frt_dim else dim - 1

            dim_coords_and_dims.append((coord.copy(), new_dim))

        # Add attributes
        attributes = test_cube.attributes.copy()

        # Could be useful for later plotting (legend for error bars).
        attributes.update(
            {
                "bootstrap_n_samples": n_bootstrap,
                "bootstrap_lower_percentile": lower_percentile,
                "bootstrap_upper_percentile": upper_percentile,
            }
        )

        test_model_name = test_cube.attributes.get("model_name")
        base_model_name = base_cube.attributes.get("model_name")
        if test_model_name is None or base_model_name is None:
            significance_name = (
                f"bootstrap_significance_{test_cube.name()}_minus_{base_cube.name()}"
            )
        else:
            field_name = test_cube.long_name or test_cube.name()
            significance_name = (
                f"bootstrap_significance_{field_name}_{test_model_name}"
                f"_minus_{base_model_name}"
            )

        # Create new significance cube.
        sig_cube = Cube(
            significance,
            long_name=(
                f"bootstrap_significance_{test_cube.long_name}_{test_cube.attributes['model_name']}_minus_{base_cube.attributes['model_name']}"
            ),
            units="1",
            attributes=attributes,
            dim_coords_and_dims=dim_coords_and_dims,
        )

        sig_cubes.append(sig_cube)

        if return_intervals:
            lower_cube = sig_cube.copy(
                data=lower_ci,
            )
            lower_cube.rename("lower_confidence_limit")

            upper_cube = sig_cube.copy(
                data=upper_ci,
            )
            upper_cube.rename("upper_confidence_limit")

            mean_cube = sig_cube.copy(
                data=mean_diff,
            )
            mean_cube.rename("mean_difference")

            lowerint_cubes.append(lower_cube)
            upperint_cubes.append(upper_cube)
            mean_cubes.append(mean_cube)

    if return_intervals:
        return sig_cubes, lowerint_cubes, upperint_cubes, mean_cubes
    else:
        return sig_cubes
