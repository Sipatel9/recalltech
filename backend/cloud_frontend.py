"""Serve the built React app and the API from one address (cloud only).

On your laptop, Vite does two jobs: it serves the React app and forwards
/api/... to FastAPI with "/api" removed. In the cloud there is no Vite, so
this small ASGI wrapper does the same two jobs:

  /api/...            -> "/api" removed, handled by FastAPI (all security
                         checks in main.py still apply)
  /, /assets/..., any page the browser opens  -> the built React app
  anything else (Siri's POST /siri/voice, /health) -> FastAPI unchanged

It only switches on when RECALLTECH_FRONTEND_DIST points at a built app,
so running locally with `npm run dev` is not affected.
"""

import mimetypes
import os
from pathlib import Path

_TEXT_TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
               ".html": "text/html", ".json": "application/json", ".svg": "image/svg+xml",
               ".webmanifest": "application/manifest+json", ".wasm": "application/wasm"}


class CloudFrontend:
    def __init__(self, app, dist_dir):
        self.app = app
        self.dist = Path(dist_dir).resolve()
        self.index = self.dist / "index.html"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        path = scope.get("path", "/")

        # 1) API calls from the React app: strip "/api" exactly like Vite.
        if path == "/api" or path.startswith("/api/"):
            new_path = path[4:] or "/"
            scope = dict(scope)
            scope["path"] = new_path
            raw = scope.get("raw_path")
            if raw:
                scope["raw_path"] = raw[4:] or b"/"
            return await self.app(scope, receive, send)

        method = scope.get("method", "GET")
        if method in ("GET", "HEAD"):
            # 2) A real file from the built app (JS, CSS, images, icons).
            file_path = self._safe_file(path)
            if file_path is not None:
                return await self._send_file(file_path, send, head=(method == "HEAD"))

            # 3) A page opened in the browser -> the React app (index.html).
            accept = _header(scope, b"accept")
            if "text/html" in accept and self.index.is_file():
                return await self._send_file(self.index, send, head=(method == "HEAD"))

        # 4) Everything else is the backend (Siri, health checks, ...).
        return await self.app(scope, receive, send)

    def _safe_file(self, url_path):
        if url_path in ("", "/"):
            return None
        candidate = (self.dist / url_path.lstrip("/")).resolve()
        # Never serve anything outside the built app folder.
        if self.dist not in candidate.parents or not candidate.is_file():
            return None
        return candidate

    async def _send_file(self, file_path, send, head=False):
        body = file_path.read_bytes()
        suffix = file_path.suffix.lower()
        content_type = _TEXT_TYPES.get(suffix) or mimetypes.guess_type(file_path.name)[0] \
            or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/json",):
            content_type += "; charset=utf-8"
        # Built files have a hash in their name, so they can be cached for a
        # long time; index.html must always be fresh after an update.
        cache = ("no-cache" if file_path == self.index
                 else "public, max-age=31536000, immutable" if "/assets/" in file_path.as_posix()
                 else "public, max-age=3600")
        headers = [
            (b"content-type", content_type.encode()),
            (b"content-length", str(len(body)).encode()),
            (b"cache-control", cache.encode()),
            (b"x-content-type-options", b"nosniff"),
            (b"referrer-policy", b"same-origin"),
        ]
        if file_path == self.index:
            headers.append((b"x-frame-options", b"DENY"))
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": b"" if head else body})


def _header(scope, name):
    for key, value in scope.get("headers", []):
        if key == name:
            return value.decode("latin-1").lower()
    return ""


def wrap_app(app):
    """Return the app wrapped for the cloud, or unchanged when not configured."""
    dist = os.environ.get("RECALLTECH_FRONTEND_DIST", "").strip()
    if dist and (Path(dist) / "index.html").is_file():
        return CloudFrontend(app, dist)
    return app
