"""Individual simulator (0.18): the « Typical households » tab of a country, served alone in a public app.

``python -m openfisca_policy_app.simulator [--port N] [--host H]`` serves the country of ``POLICY_APP_COUNTRY``
(languages: ``POLICY_APP_LANGUAGES`` / ``POLICY_APP_LANGUAGE``), as ``python -m openfisca_policy_app.shiny`` does for a
lab. The person enters their own situation in the « Composition » form, open from the start, and reads the cascade of
their incomes, the side view and the average and marginal rates. No survey is read and no data is served: any adapter
of the typical households contract is a simulator (``docs/cas-types-contrat.md``, section « Mode simulateur »).
Each Shiny session writes one anonymous usage line (:mod:`openfisca_policy_app.shiny.usage`).
"""

from __future__ import annotations

import argparse


def create_simulator_app(country=None, language: str | None = None, languages=None):
    """Simulator app of ``country`` (default: the entry point named by ``POLICY_APP_COUNTRY``).

    Same languages as :func:`openfisca_policy_app.shiny.app.create_app`; ``ValueError`` if the country does not
    implement the typical households contract.
    """
    from openfisca_policy_app.shiny.app import create_app

    return create_app(country, language, languages=languages, simulator=True)


def main(argv=None) -> None:
    from openfisca_policy_app.shiny.usage import UsageLog

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    arguments = parser.parse_args(argv)
    app = create_simulator_app()
    app.starlette_app = UsageLog(app.starlette_app)
    app.run(host=arguments.host, port=arguments.port)


if __name__ == "__main__":
    main()
