# © Crown copyright, Met Office (2022-2026) and CSET contributors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0

"""Load radiosonde tephigram recipes."""

from CSET.recipes import Config, RawRecipe, get_models


def load(conf: Config):
    """Yield radiosonde tephigram recipes."""
    if not conf.RADIOSONDE_TEPHIGRAM:
        return

    models = get_models(conf.asdict())
    observation_models = [
        model for model in models if "CARDINGTON" in model["name"].upper()
    ]
    forecast_models = [
        model for model in models if "CARDINGTON" not in model["name"].upper()
    ]

    if len(observation_models) != 1:
        raise ValueError(
            "Exactly one Cardington radiosonde input must be configured; "
            f"found {len(observation_models)}."
        )
    if len(forecast_models) != 1:
        raise ValueError(
            "Exactly one forecast model must be configured for the "
            "Cardington radiosonde diagnostics; "
            f"found {len(forecast_models)}."
        )

    observation_model = observation_models[0]
    forecast_model = forecast_models[0]

    yield RawRecipe(
        recipe="radiosonde_tephigram.yaml",
        variables={
            "OBS_NAME": observation_model["name"],
            "MODEL_NAME": forecast_model["name"],
            "PLOT_VARNAME": "tephigram",
            "TRAJECTORY_FOLLOWING": bool(conf.RADIOSONDE_TRAJECTORY_FOLLOWING),
        },
        model_ids=[observation_model["id"], forecast_model["id"]],
        aggregation=False,
    )
