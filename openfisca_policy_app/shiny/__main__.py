"""``python -m openfisca_policy_app.shiny [--port N] [--host H]``: serve the country of POLICY_APP_COUNTRY.

Each Shiny session writes one anonymous usage line (:mod:`openfisca_policy_app.shiny.usage`).
"""

import argparse

from openfisca_policy_app.shiny.app import create_app
from openfisca_policy_app.shiny.usage import UsageLog

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=8000)
arguments = parser.parse_args()
app = create_app()
app.starlette_app = UsageLog(app.starlette_app)
app.run(host=arguments.host, port=arguments.port)
