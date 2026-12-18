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

"""Plotting operators."""

from CSET.operators.plot._hinton import hinton_plot
from CSET.operators.plot._histogram import plot_histogram_series
from CSET.operators.plot._scatter import plot_scatter_series, qq_plot, scatter_plot
from CSET.operators.plot._series import (
    plot_line_series,
    plot_line_series_with_error_bars,
    plot_vertical_line_series,
)
from CSET.operators.plot._spatial import (
    spatial_contour_plot,
    spatial_multi_pcolormesh_plot,
    spatial_pcolormesh_plot,
    vector_plot,
)

__all__ = [
    "hinton_plot",
    "plot_histogram_series",
    "plot_line_series",
    "plot_line_series_with_error_bars",
    "plot_scatter_series",
    "plot_vertical_line_series",
    "qq_plot",
    "scatter_plot",
    "spatial_contour_plot",
    "spatial_multi_pcolormesh_plot",
    "spatial_pcolormesh_plot",
    "vector_plot",
]
