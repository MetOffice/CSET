"""Rose edit widget: a boolean toggle button with custom labels."""

import shlex

try:
    from rose.config_editor.valuewidget.booltoggle import BoolToggleValueWidget
except ImportError:
    from metomi.rose.config_editor.valuewidget.booltoggle import (
        BoolToggleValueWidget,
    )

DEFAULT_LABELS = ("Off", "On")


class LabelledToggle(BoolToggleValueWidget):
    """A boolean toggle button whose off/on labels are set in metadata."""

    def __init__(self, value, metadata, set_value, hook, arg_str=None):
        super().__init__(value, metadata, set_value, hook, arg_str)
        labels = shlex.split(arg_str) if arg_str else []
        off_label, on_label = (labels + list(DEFAULT_LABELS)[len(labels) :])[:2]
        if off_label == on_label:
            off_label, on_label = DEFAULT_LABELS
        false_value, true_value = self.allowed_values
        self.label_dict = {false_value: off_label, true_value: on_label}
        if self.value in self.label_dict:
            self.button.set_label(self.label_dict[self.value])
