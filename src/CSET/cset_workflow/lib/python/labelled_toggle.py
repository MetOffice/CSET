"""Make the LabelledToggle widget visible to rose edit.

The widget code lives in meta/lib/python/widget/labelled_toggle.py, but
rose edit looks for widgets in this folder (lib/python). This file just
loads the real widget from there and passes it along.
"""

import os

this_folder = os.path.dirname(os.path.abspath(__file__))
workflow_folder = os.path.join(this_folder, "..", "..")
widget_file = os.path.join(
    workflow_folder, "meta", "lib", "python", "widget", "labelled_toggle.py"
)


def load_widget_module(path):
    """Load a Python file by its path, on either Python 2 or Python 3."""
    # rose 2 will be using python 3 so this ensures the correct python file is used
    try:
        # python 3
        import importlib.util

        spec = importlib.util.spec_from_file_location("labelled_toggle_widget", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except ImportError:
        # fallback to python 2 for now...
        import imp

        return imp.load_source("labelled_toggle_widget", path)
