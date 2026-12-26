"""openfisca-policy-app: generic engine for country policy-simulation apps.

``openfisca_policy_app.engine`` has no user-interface dependency: a country adapter implements
:class:`~openfisca_policy_app.engine.Country` and the engine builds the baseline / reform pair,
computes aggregates and CEQ statistics, and returns a :class:`~openfisca_policy_app.engine.Result`.
"""

__version__ = "0.16.0"
