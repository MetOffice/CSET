CATEGORIES = frozenset({"diagnostics", "observations", "verification"})
PLOT_TYPES = frozenset({...})  # unchanged
LEVEL_TYPES = frozenset({"model", "pressure", "surface", "$LEVELTYPE"})
OBSERVATION_TYPES = frozenset({"nimrod", "point", "cardington"})
AGGREGATION_TYPES = frozenset({"all", "hour of day", "validity time", "lead time"})


BOOLEAN_METADATA = frozenset({"ensembles", "derived"})

DEFAULT_METADATA = {
    "level_type": "unknown",
    "aggregation_type": "none",
    "ensembles": False,
    "observation_type": "none",
    "derived": False,
    "plot_type": "unknown",
}

ENFORCED_METADATA = {
    "category": CATEGORIES,
    "plot_type": PLOT_TYPES | {DEFAULT_METADATA["plot_type"]},
    "level_type": LEVEL_TYPES | {DEFAULT_METADATA["level_type"]},
    "aggregation_type": AGGREGATION_TYPES | {DEFAULT_METADATA["aggregation_type"]},
    "observation_type": OBSERVATION_TYPES | {DEFAULT_METADATA["observation_type"]},
}

REQUIRED_KEYS = frozenset({"category"})


def validate_metadata(meta: dict) -> None:
    """Raise ValueError if recipe metadata is missing or invalid."""
    missing = REQUIRED_KEYS - meta.keys()
    if missing:
        raise ValueError(f"Missing required metadata: {sorted(missing)}")

    for key in BOOLEAN_METADATA:
        value = meta.get(key, DEFAULT_METADATA[key])
        if not isinstance(value, bool):
            raise TypeError(f"{key}={value!r} must be true or false")

    for key, allowed in ENFORCED_METADATA.items():
        value = meta.get(key, DEFAULT_METADATA.get(key))
        if not isinstance(value, str) or value not in allowed:
            raise ValueError(f"{key}={value!r} not in {sorted(allowed)}")
