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

"""
Send a notification email linking to the output page.

Sends a notification email to the user of the workflow when it has completed,
with a link to the output webpage.
"""

import os
import subprocess
from pathlib import Path


def get_home_page_address():
    """Derive the address of the output page based directory structure."""
    try:
        web_dir = os.environ["WEB_DIR"]
    except KeyError as err:
        raise ValueError("WEB_DIR not set.") from err
    try:
        web_addr = os.environ["WEB_ADDR"]
    except KeyError as err:
        raise ValueError("WEB_ADDR not set.") from err

    path = web_dir.split("/public_html/")
    if len(path) == 1:
        path = web_dir.split("/Public/")
    if len(path) == 1:
        raise ValueError("Cannot determine web address.")
    base_address = web_addr.strip("/")
    return f"{base_address}/{path[-1]}"


def get_failed_recipes() -> dict[str, list[str]]:
    """Return failed recipe names grouped by cycle point or aggregation."""
    failed_dir = Path(os.environ["CYLC_WORKFLOW_SHARE_DIR"]) / "failed_recipes"
    if not failed_dir.is_dir():
        return {}
    failed = {}
    for group_dir in sorted(p for p in failed_dir.iterdir() if p.is_dir()):
        recipes = sorted(p.name for p in group_dir.iterdir() if p.is_dir())
        if recipes:
            failed[group_dir.name] = recipes
    return failed


# TODO possibly update this to use html so we get prettier formatting.
def run():
    """Run workflow script."""
    subject = "CSET webpage ready"
    try:
        body = f"The webpage for your run of CSET is now ready. You can view it here:\n{get_home_page_address()}"
    except ValueError:
        body = "The webpage for your run of CSET is now ready, though the address could not be determined.\nCheck that WEB_ADDR and WEB_DIR are set correctly, then consider filing a bug report at https://github.com/MetOffice/CSET"

    # if there are failed recipes, we inform the user
    # letting them know where they can find the failed recipes
    failed_recipes = get_failed_recipes()
    if failed_recipes:
        n_failed = sum(len(recipes) for recipes in failed_recipes.values())
        subject += f" ({n_failed} recipes failed)"
        body += (
            "\n\nThe following recipes failed to bake. Their error and output logs can be found in: "
            f"{os.environ['CYLC_WORKFLOW_SHARE_DIR']}/failed_recipes/"
        )
        for group, recipes in failed_recipes.items():
            header = "Aggregation" if group == "aggregation" else f"Cycle {group}"
            body += f"\n\n{header}:\n" + "\n".join(f"  {recipe}" for recipe in recipes)

    subprocess.run(
        ["mail", "-s", subject, os.environ["USER"]],
        input=body,
        text=True,
        check=True,
        shell=False,
    )


if __name__ == "__main__":  # pragma: no cover
    run()
