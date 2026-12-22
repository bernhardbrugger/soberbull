"""The local dashboard (this machine only): one module per page, a shared context and guard.

`create_app` builds the Starlette application, `run` serves it. The pieces of HTML that tests and
other modules use are re-exported here.
"""

from __future__ import annotations

from .app import create_app, run
from .probe import probe
from .widgets import heat_tiles, price_chart, treemap

__all__ = ["create_app", "run", "probe", "heat_tiles", "price_chart", "treemap"]
