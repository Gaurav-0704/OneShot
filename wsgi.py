"""
wsgi.py — Gunicorn entry point for Railway / production deployments.

Gunicorn imports `application` from this module.
We use 1 worker + threads so the background pipeline thread and SSE
streaming both work correctly (multi-worker would split state).
"""
import os
from pathlib import Path

from webapp.app import create_app

# Gunicorn is the deployed entry point, so production rules apply here: the app
# refuses to start without APP_PASSWORD and SECRET_KEY. ONESHOT_ENV=local opts
# out, for running gunicorn on a private machine only.
_production = os.environ.get("ONESHOT_ENV", "").strip().lower() != "local"
application = create_app(Path(__file__).resolve().parent, production=_production)
app = application  # Flask dev server fallback alias
