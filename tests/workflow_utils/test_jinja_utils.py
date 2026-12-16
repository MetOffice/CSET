# © Crown copyright, Met Office (2022-2025) and CSET contributors.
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

"""Tests for jinja_utils functions."""

import base64
import json
from pathlib import Path

from jinja2 import Environment, Undefined

from CSET.cset_workflow.lib.python import jinja_utils


def test_b64json_list():
    """Check a list can be encoded as base64ed JSON."""
    input_list = [1, "two", 3.0]
    expected = "WzEsICJ0d28iLCAzLjBd"
    actual = jinja_utils.b64json(input_list)
    assert actual == expected


def test_b64json_dict():
    """Check a dictionary can be encoded as base64ed JSON."""
    input_dict = {"foo": 1, "bar": {"baz": 2}}
    expected = "eyJmb28iOiAxLCAiYmFyIjogeyJiYXoiOiAyfX0="
    actual = jinja_utils.b64json(input_dict)
    assert actual == expected


def test_b64json_remove_rose_suite_variables():
    """Check reference to circular ROSE_SUITE_VARIABLES is removed."""
    input_dict = {"foo": 1, "ROSE_SUITE_VARIABLES": 2, "bar": 3}
    encoded = jinja_utils.b64json(input_dict)
    assert "ROSE_SUITE_VARIABLES" not in json.loads(base64.b64decode(encoded))


def test_get_models():
    """Check a list of model dictionaries can be built."""
    ROSE_SUITE_VARIABLES = {
        "m1_name": "foo",
        "m1_number": 1000,
        "m2_name": "bar",
        "m2_number": 2000,
    }
    models = jinja_utils.get_models(ROSE_SUITE_VARIABLES)
    expected_models = [
        {"id": 1, "name": "foo", "number": 1000},
        {"id": 2, "name": "bar", "number": 2000},
    ]
    assert isinstance(models, list)
    assert models == expected_models


def test_cardington_uses_dedicated_fetch_task():
    """Cardington must not be sent through the generic forecast retriever."""
    flow_path = (
        Path(__file__).parents[2] / "src" / "CSET" / "cset_workflow" / "flow.cylc"
    )
    workflow_dir = flow_path.parent
    environment = Environment(
        undefined=Undefined,
    )
    flow = flow_path.read_text()
    flow = flow.replace(
        '{% from "jinja_utils" import b64json, get_models %}',
        "",
    )
    flow = "\n".join(line for line in flow.splitlines() if "{% include " not in line)
    template = environment.from_string(flow)
    template.globals["b64json"] = jinja_utils.b64json
    template.globals["get_models"] = jinja_utils.get_models
    rose_variables = {
        "CARDINGTON_SINGLE_POINT_TIME_SERIES": True,
        "CARDINGTON_INTERVAL": "30min",
        "CARDINGTON_MODEL_ID": 2,
        "CSET_CYCLING_MODE": "case_study",
        "CSET_CASE_DATES": ["20230620T1200Z"],
        "CSET_TRIAL_CYCLE_PERIOD": "",
        "CSET_TRIAL_START_DATE": "",
        "CSET_TRIAL_END_DATE": "",
        "ANALYSIS_LENGTH": "PT1H",
        "NIMROD_RADAR_OBS": False,
        "GPM_OBS": False,
        "m1_name": "RAL3P3P1-UM",
        "m1_data_source": "filesystem",
        "m1_data_path": "/forecast/model.nc",
        "m1_date_type": "initiation",
        "m1_data_period": "PT1H",
        "m1_analysis_offset": "PT0H",
        "m2_name": "Cardington",
        "m2_data_source": "mass",
        "m2_data_path": "/ignored/by-cardington",
        "m2_date_type": "initiation",
        "m2_data_period": "PT1H",
        "m2_analysis_offset": "PT0H",
    }
    rendered = template.render(
        ROSE_SUITE_VARIABLES=rose_variables,
        **rose_variables,
    )

    assert "[[fetch_cardington]]" in rendered
    assert 'ROSE_APP_COMMAND_KEY = "fetchcardington"' in rendered
    assert "CARDINGTON_MODEL_IDENTIFIER = 2" in rendered
    assert "[[fetch_fcst_m1]]" in rendered
    assert "[[fetch_fcst_m2]]" not in rendered

    rendered_variables = {
        "models": [
            {"id": 1, "name": "RAL3P3P1-UM"},
            {"id": 2, "name": "Cardington"},
        ],
        "CARDINGTON_SINGLE_POINT_TIME_SERIES": True,
        "CARDINGTON_MODEL_ID": 2,
        "CSET_CYCLING_MODE": "case_study",
        "CSET_CASE_DATES": ["20230620T1200Z"],
        "CSET_TRIAL_CYCLE_PERIOD": "",
        "CSET_TRIAL_START_DATE": "",
        "CSET_TRIAL_END_DATE": "",
        "RUN_METPLUS_POINT_STAT": True,
        "RUN_METPLUS_ENSEMBLE_STAT": True,
        "SELECT_SUBAREA": False,
    }
    for include_name in (
        "includes/metplus_common.cylc",
        "includes/metplus_point_stat.cylc",
        "includes/metplus_ensemble_stat.cylc",
    ):
        include_template = environment.from_string(
            (workflow_dir / include_name).read_text()
        )
        rendered_include = include_template.render(**rendered_variables)
        assert "m2" not in rendered_include
