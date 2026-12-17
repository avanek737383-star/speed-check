#!/usr/bin/env python3
"""Speed Check — ad-free speed test service.

Serves the static page plus local test endpoints so the browser can
measure the device<->NUC link (LAN / Tailscale). The "Internet" mode
runs entirely in the browser against Cloudflare's edge; this server
is not involved in that measurement.
"""
import http.server
import os
import urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(ROOT, "public")
CHUNK = os.urandom(65536)  # incompressible-ish payload, reused
MAX_BYTES = 200_000_000


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=PUBLIC, **kw)

    def log_message(self, *a):
        pass

    def _no_store(self):
        self._cache_header_sent = True
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")

    def send_response(self, *a, **kw):
        self._cache_header_sent = False
        super().send_response(*a, **kw)

    def end_headers(self):
        # Static page (Andrew Dec 17): SimpleHTTPRequestHandler sends
        # only Last-Modified, so iOS Safari heuristically caches the
        # HTML and reopening the launcher served the pre-update UI
        # (green Done pill, short upload) with no revalidation.
        # no-cache = store but ALWAYS revalidate (cheap 304 when
        # unchanged via If-Modified-Since), so updates load on the
        # next open with no Safari cache clear. API paths already
        # sent no-store via _no_store and are left alone.
        if not getattr(self, "_cache_header_sent", False):
            self.send_header("Cache-Control", "no-cache, must-revalidate")
        super().end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/ping":
            body = b"pong"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self._no_store()
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/down":
            qs = urllib.parse.parse_qs(parsed.query)
            try:
                n = int(qs.get("bytes", ["1000000"])[0])
            except ValueError:
                n = 1000000
            n = max(0, min(n, MAX_BYTES))
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(n))
            self._no_store()
            self.end_headers()
            remaining = n
            try:
                while remaining > 0:
                    piece = CHUNK if remaining >= len(CHUNK) else CHUNK[:remaining]
                    self.wfile.write(piece)
                    remaining -= len(piece)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if parsed.path == "/api/health":
            try:
                with open(os.path.join(ROOT, "VERSION")) as f:
                    version = f.read().strip()
            except OSError:
                version = "unknown"
            body = ('{"status":"ok","version":"%s"}' % version).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self._no_store()
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/up":
            length = int(self.headers.get("Content-Length") or 0)
            remaining = length
            while remaining > 0:
                data = self.rfile.read(min(65536, remaining))
                if not data:
                    break
                remaining -= len(data)
            body = str(length - remaining).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self._no_store()
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8115"))
    http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
