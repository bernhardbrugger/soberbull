"""Everything that keeps the dashboard a local, single-user tool: host check, token cookie,
origin check, no caching, a content policy without scripts (the desk's edit mode asks for its own script)."""

from __future__ import annotations

import hashlib
import hmac
from contextvars import ContextVar
from urllib.parse import urlsplit

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from .. import (
    ui_prefs,
)

COOKIE = "qd_session"
PREFS: ContextVar[dict] = ContextVar("soberbull_prefs", default=ui_prefs.DEFAULTS)
# the request being answered: (method, path, query items), so a page can name its own address
CURRENT: ContextVar[tuple[str, str, tuple[tuple[str, str], ...]] | None] = ContextVar(
    "soberbull_request", default=None
)


class Guard(BaseHTTPMiddleware):
    """Everything that keeps this a local, single-user tool: host check against DNS rebinding,
    a secret token exchanged once for a strict cookie, origin check on every POST, no caching,
    a content policy that allows no scripts at all."""

    def __init__(self, app, token: str, port: int):
        super().__init__(app)
        self.token = token
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.cookie = hmac.new(token.encode(), b"cookie", hashlib.sha256).hexdigest()

    async def dispatch(self, request: Request, call_next):
        if request.headers.get("host", "") not in self.hosts:
            return self._finish(Response("Bad host header.", status_code=400))
        PREFS.set(ui_prefs.load())
        CURRENT.set((request.method, request.url.path, tuple(request.query_params.multi_items())))
        offered = request.query_params.get("token")
        if request.method == "GET" and request.url.path == "/" and offered is not None:
            if not hmac.compare_digest(offered, self.token):
                return self._finish(Response("Forbidden.", status_code=403))
            resp = RedirectResponse("/today", status_code=303)  # the daily look comes first
            resp.set_cookie(COOKIE, self.cookie, httponly=True, samesite="strict", path="/")
            return self._finish(resp)
        if not hmac.compare_digest(request.cookies.get(COOKIE, ""), self.cookie):
            body = "Open the link that `soberbull dashboard` printed in your terminal."
            return self._finish(Response(body, status_code=401))
        if request.method == "POST" and not self._same_origin(request):
            return self._finish(Response("Bad origin.", status_code=403))
        return self._finish(await call_next(request))

    def _same_origin(self, request: Request) -> bool:
        # Browsers say so themselves; fall back to Origin or Referer for the rest. "null" never counts.
        if request.headers.get("sec-fetch-site") == "same-origin":
            return True
        given = request.headers.get("origin") or request.headers.get("referer") or ""
        parts = urlsplit(given)
        return parts.scheme == "http" and parts.netloc in self.hosts

    @staticmethod
    def _finish(resp: Response) -> Response:
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        # "no-referrer" would make browsers send "Origin: null" on form posts and fail the check.
        resp.headers["Referrer-Policy"] = "same-origin"
        # A page that needs the desk's own script says so; every other page allows no script.
        scripts = "x-qd-scripts" in resp.headers
        if scripts:
            del resp.headers["x-qd-scripts"]
        resp.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
            "base-uri 'none'; frame-ancestors 'none'"
            + ("; script-src 'self'; connect-src 'self'" if scripts else "")
        )
        return resp
