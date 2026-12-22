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

"""Operators to perform various kind of filtering."""

import logging

import iris
import iris.cube
import iris.exceptions
import numpy as np

from CSET._common import iter_maybe

logger = logging.getLogger(__name__)


def apply_mask(
    original_field: iris.cube.Cube | iris.cube.CubeList,
    masks: iris.cube.Cube | iris.cube.CubeList,
) -> iris.cube.Cube | iris.cube.CubeList:
    """Apply a mask to given data as a masked array.

    Parameters
    ----------
    original_field: iris.cube.Cube | iris.cube.CubeList
        The field(s) to be masked.

    masks: iris.cube.Cube | iris.cube.CubeList
        The mask(s) being applied to the original field(s).

    Returns
    -------
    masked_field: iris.cube.Cube | iris.cube.CubeList
        A cube or cubelist of the masked field(s).

    Notes
    -----
    The mask is first converted to 1s and NaNs before multiplication with
    the original data.

    As discussed in generate_mask, you can combine multiple masks in a
    recipe using other functions before applying the mask to the data.

    Examples
    --------
    >>> land_points_only = apply_mask(temperature, land_mask)
    """
    masked_fields = iris.cube.CubeList([])

    original_field, masks = _match_masks_to_fields(masks, original_field)

    for M, F in zip(iter_maybe(masks), iter_maybe(original_field), strict=True):
        # Ensure mask data are floats and only 1s or NaNs.
        M.data = np.float64(M.data)
        M.data[M.data == 0.0] = np.nan
        M.data[~np.isnan(M.data)] = 1.0
        logger.info(
            "Mask set to 1 or 0s, if addition of multiple masks results"
            "in values > 1 these are set to 1."
        )
        masked_field = F.copy()
        masked_field.data *= M.data
        masked_field.attributes["mask"] = f"mask_of_{F.name()}"
        masked_fields.append(masked_field)
    if len(masked_fields) == 1:
        return masked_fields[0]
    else:
        return masked_fields


def _get_model_names(cubes: iris.cube.Cube | iris.cube.CubeList) -> set[str] | None:
    """Return the model names found in the cubes, or None if there are none."""
    if isinstance(cubes, iris.cube.Cube):
        cubes = [cubes]

    model_names = set()
    for cube in cubes:
        name = cube.attributes.get("model_name")
        if name is not None:
            model_names.add(name)

    if not model_names:
        return None
    return model_names


def _match_masks_to_fields(
    mask: iris.cube.Cube | iris.cube.CubeList,
    fields: iris.cube.Cube | iris.cube.CubeList,
) -> tuple[iris.cube.Cube | iris.cube.CubeList, iris.cube.Cube | iris.cube.CubeList]:
    """Pair each field with the mask for its model.

    Fields without a matching mask are dropped. If the masks have no
    model_name, they are paired with the fields by position instead.
    """
    if isinstance(fields, iris.cube.Cube):
        return fields, mask

    if isinstance(mask, iris.cube.Cube):
        mask = iris.cube.CubeList([mask])

    mask_models = _get_model_names(mask)
    if mask_models is None:
        logger.warning(
            "No model names found in the mask cube(s) therefore masks and models may be mismatched."
        )
        if len(mask) == len(fields):
            return fields, mask
        # this will probably not happen but good to ensure
        raise ValueError(
            f"Got {len(mask)} mask fields for {len(fields)} models, but the mask "
            "has no model_name attribute, so it can't be matched to a model. "
        )

    field_models = _get_model_names(fields) or set()
    filtered = fields.extract(
        iris.AttributeConstraint(model_name=lambda name: name in mask_models)
    )
    if not filtered:
        raise ValueError(
            f"None of the mask model_names {sorted(mask_models)} match the field "
            f"model_names {sorted(field_models)}. Check that model_name is set "
            "consistently on the masks and fields."
        )

    if models_without_mask := sorted(field_models - mask_models):
        logger.warning("No mask for models %s; dropping them.", models_without_mask)
    if masks_without_model := sorted(mask_models - field_models):
        logger.warning("These masks have no matching model: %s", masks_without_model)

    masks_by_model = {m.attributes["model_name"]: m for m in mask}
    matched_masks = iris.cube.CubeList(
        masks_by_model[field.attributes["model_name"]] for field in filtered
    )
    return filtered, matched_masks


def filter_cubes(
    cube: iris.cube.Cube | iris.cube.CubeList,
    constraint: iris.Constraint,
    **kwargs,
) -> iris.cube.Cube:
    """Filter a CubeList down to a single Cube based on a constraint.

    Arguments
    ---------
    cube: iris.cube.Cube | iris.cube.CubeList
        Cube(s) to filter
    constraint: iris.Constraint
        Constraint to extract

    Returns
    -------
    iris.cube.Cube

    Raises
    ------
    ValueError
        If the constraint doesn't produce a single cube.
    """
    filtered_cubes = cube.extract(constraint)
    # Return directly if already a cube.
    if isinstance(filtered_cubes, iris.cube.Cube):
        return filtered_cubes
    # Check filtered cubes is a CubeList containing one cube.
    if isinstance(filtered_cubes, iris.cube.CubeList) and len(filtered_cubes) == 1:
        return filtered_cubes[0]
    else:
        raise ValueError(
            f"Constraint doesn't produce single cube. Constraint: {constraint}"
            f"\nSource: {cube}\nResult: {filtered_cubes}"
        )


def filter_multiple_cubes(
    cubes: iris.cube.Cube | iris.cube.CubeList,
    optional: bool = False,
    **kwargs,
) -> iris.cube.CubeList:
    """Filter a CubeList on multiple constraints, returning another CubeList.

    Arguments
    ---------
    cube: iris.cube.Cube | iris.cube.CubeList
        Cube(s) to filter
    constraint: iris.Constraint
        Constraint to extract. This must be a named argument. There can be any
        number of additional constraints, they just need unique names.

    Returns
    -------
    iris.cube.CubeList

    optional: bool
        If true, return an empty CubeList when none of the constraints match.

    Raises
    ------
    ValueError
        Some constraints don't produce any cubes and ``optional`` is false.
    """
    # Ensure input is a CubeList.
    if isinstance(cubes, iris.cube.Cube):
        cubes = iris.cube.CubeList((cubes,))
    if len(kwargs) < 1:
        raise ValueError("Must have at least one constraint.")
    # Switch to extract due to lack of instance requiring one cube per
    # constraint.
    try:
        filtered_cubes = cubes.extract(kwargs.values())
    except iris.exceptions.ConstraintMismatchError as err:
        if optional:
            return iris.cube.CubeList()
        raise ValueError("The constraints don't produce a cube or cubelist.") from err
    if len(filtered_cubes) == 0:
        if optional:
            return iris.cube.CubeList()
        raise ValueError("No cubes loaded. Please check your constraints.")
    return filtered_cubes


def generate_mask(
    mask_field: iris.cube.Cube | iris.cube.CubeList,
    condition: str,
    value: float,
) -> iris.cube.Cube | iris.cube.CubeList:
    """Generate a mask to remove data not meeting conditions.

    Parameters
    ----------
    mask_field: iris.cube.Cube | iris.cube.CubeList
        The field(s) to be used for creating the mask.
    condition: str
        The type of condition applied, six available options:
        'eq','ne','lt','le','gt', and 'ge'. The condition is consistent
        regardless of whether mask_field is a cube or CubeList.
        The conditions are as follows
        eq: equal to,
        ne: not equal to,
        lt: less than,
        le: less than or equal to,
        gt: greater than,
        ge: greater than or equal to.
    value: float
        The value on the right hand side of the condition. The value is
        consistent regardless of whether mask_field is a cube or CubeList.

    Returns
    -------
    mask: iris.cube.Cube | iris.cube.CubeList
        Mask(s) meeting the condition applied.

    Raises
    ------
    ValueError: Unexpected value for condition. Expected eq, ne, gt, ge, lt, le.
                Got {condition}.
        Raised when condition is not supported.

    Notes
    -----
    The mask is created in the opposite sense to numpy.ma.masked_arrays. This
    method was chosen to allow easy combination of masks together outside of
    this function using maths.addition or maths.multiplication depending on
    applicability. The combinations can be of any fields such as orography >
    500 m, and humidity == 100 %.

    The conversion to a masked array occurs in the apply_mask routine, which
    should happen after all relevant masks have been combined.

    Examples
    --------
    >>> land_mask = generate_mask(land_sea_mask,'gt',1)
    """
    mask_list = iris.cube.CubeList([])
    for cube in iter_maybe(mask_field):
        mask = cube.copy()
        mask.data[:] = 0.0
        match condition:
            case "eq":
                mask.data[cube.data == value] = 1.0
            case "ne":
                mask.data[cube.data != value] = 1.0
            case "gt":
                mask.data[cube.data > value] = 1.0
            case "ge":
                mask.data[cube.data >= value] = 1.0
            case "lt":
                mask.data[cube.data < value] = 1.0
            case "le":
                mask.data[cube.data <= value] = 1.0
            case _:
                raise ValueError("""Unexpected value for condition. Expected eq, ne,
                                  gt, ge, lt, le. Got {condition}.""")
        mask.attributes["mask"] = f"mask_for_{cube.name()}_{condition}_{value}"
        mask.rename(f"mask_for_{cube.name()}_{condition}_{value}")
        mask.units = "1"
        mask_list.append(mask)

    if len(mask_list) == 1:
        return mask_list[0]
    else:
        return mask_list
