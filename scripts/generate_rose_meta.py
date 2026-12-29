#!/usr/bin/env python3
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

"""Generates the rose-meta.conf files from their templates.

To use, simply execute this script and it will regenerate each rose-meta.conf
that has a rose-meta.conf.jinja2 template next to it.

$ ./scripts/generate_rose_meta.py
"""

import sys
from pathlib import Path

import jinja2

workflow_folder = Path(__file__).resolve().parent.parent / "src/CSET/cset_workflow"
sys.path.insert(0, str(workflow_folder / "lib/python"))
from field_names import SURFACE_FIELD_NAMES

env = jinja2.Environment(autoescape=False, lstrip_blocks=True, trim_blocks=True)
for folder in [workflow_folder / "meta", workflow_folder / "meta/diagnostics"]:
    source = folder / "rose-meta.conf.jinja2"
    if not source.exists():
        continue
    rendered = env.from_string(source.read_text()).render(
        SURFACE_FIELD_NAMES=SURFACE_FIELD_NAMES,
    )
    if not rendered.endswith("\n"):
        rendered += "\n"
    (folder / "rose-meta.conf").write_text(rendered)
    header = (
        "# DO NOT EDIT: generated from rose-meta.conf.jinja2 by\n"
        "# scripts/generate_rose_meta.py. Edit the template or\n"
        "# lib/python/field_names.py instead.\n\n"
    )
    (folder / "rose-meta.conf").write_text(header + rendered)
