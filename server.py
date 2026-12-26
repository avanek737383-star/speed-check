#!/usr/bin/env python3
"""Speed Check — ad-free speed test service.

Serves the static page plus local test endpoints so the browser can
measure the device<->NUC link (LAN / Tailscale). The "Internet" mode
runs entirely in the browser against Cloudflare's edge; this server
is not involved in that measurement.
"""
import http.server
import json
import os
import threading
import time
import urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(ROOT, "public")
CHUNK = os.urandom(65536)  # incompressible-ish payload, reused
MAX_BYTES = 200_000_000
# Persistent test history (Andrew Dec 23: like the Speedtest app, not
# just this session/device). Stored server-side on the NUC so every
# device opening Speed Check sees the same recent tests. Tailnet-only
# service; entries are validated and capped.
HISTORY_FILE = os.environ.get("SPEEDCHECK_HISTORY", os.path.join(ROOT, "history.json"))
HISTORY_MAX = 5000  # years of tests (Andrew Dec 24), ~200B/entry
_history_lock = threading.Lock()


def _load_history():
    try:
        with open(HISTORY_FILE) as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_history(entries):
    tmp = HISTORY_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(entries, f)
    os.replace(tmp, HISTORY_FILE)


def _clean_entry(raw):
    try:
        entry = {
            "t": int(raw.get("t") or int(time.time() * 1000)),
            "down": float(raw["down"]),
            "up": float(raw["up"]),
            "ping": float(raw["ping"]),
            "jitter": float(raw.get("jitter") or 0),
        }
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 < entry["t"] < 4102444800000):
        return None
    for k in ("down", "up", "ping", "jitter"):
        if not (0 <= entry[k] <= 100000):
            return None
    if raw.get("mode") in ("internet", "nuc"):
        entry["mode"] = raw["mode"]
    # v2.6.0: test kind + actual bytes moved (Andrew Dec 26: show how
    # much data each test used, summed above the history).
    if raw.get("kind") in ("speed", "video"):
        entry["kind"] = raw["kind"]
    for key in ("downBytes", "upBytes", "dataBytes"):
        try:
            v = int(raw[key])
            if 0 <= v <= 10_000_000_000:
                entry[key] = v
        except (KeyError, TypeError, ValueError):
            pass
    q = raw.get("quality")
    if isinstance(q, str) and q.strip():
        entry["quality"] = "".join(c for c in q.strip()[:32] if c.isprintable())
    # Device identifier + location (Andrew Dec 24): compare results
    # across devices/places, filter history by year/device in the UI.
    for key in ("device", "deviceId"):
        v = raw.get(key)
        if isinstance(v, str) and v.strip():
            entry[key] = "".join(c for c in v.strip()[:64] if c.isprintable())
    try:
        lat, lon = float(raw["lat"]), float(raw["lon"])
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            entry["lat"], entry["lon"] = round(lat, 5), round(lon, 5)
            acc = float(raw.get("acc") or 0)
            if 0 <= acc <= 100000:
                entry["acc"] = round(acc)
    except (KeyError, TypeError, ValueError):
        pass
    return entry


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
        if parsed.path == "/api/history":
            with _history_lock:
                entries = _load_history()
            body = json.dumps({"history": entries}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self._no_store()
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/stats":
            # v2.6.0: aggregate stats for the app header strip and the
            # portfolio project entry (Andrew Dec 26: total tests ran,
            # total data, pushed to the website entry too). CORS is
            # already * via _no_store, so the public portfolio page can
            # read this when the visitor is on the tailnet.
            with _history_lock:
                entries = _load_history()
            speed = [e for e in entries if e.get("kind") != "video"]
            def avg(rows, k):
                vals = [e[k] for e in rows if isinstance(e.get(k), (int, float))]
                return round(sum(vals) / len(vals), 1) if vals else None
            stats = {
                "totalTests": len(entries),
                "speedTests": len(speed),
                "videoTests": len(entries) - len(speed),
                "totalDataBytes": sum(e.get("dataBytes", 0) for e in entries),
                "avgDown": avg(speed, "down"), "avgUp": avg(speed, "up"),
                "avgPing": avg(speed, "ping"),
                "bestDown": max([e["down"] for e in speed], default=None),
                "lastTest": entries[0].get("t") if entries else None,
            }
            body = json.dumps(stats).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self._no_store()
            self.end_headers()
            self.wfile.write(body)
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
        if parsed.path == "/api/history":
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > 8192:
                self.send_error(400)
                return
            try:
                raw = json.loads(self.rfile.read(length))
            except ValueError:
                self.send_error(400)
                return
            entry = _clean_entry(raw if isinstance(raw, dict) else {})
            if entry is None:
                self.send_error(400)
                return
            with _history_lock:
                entries = _load_history()
                # Dedupe by timestamp+result so re-posting a migrated
                # localStorage entry (or a retry) never doubles it.
                entries = [e for e in entries if not (
                    e.get("t") == entry["t"] and e.get("down") == entry["down"]
                    and e.get("up") == entry["up"])]
                entries.append(entry)
                entries.sort(key=lambda e: e.get("t", 0), reverse=True)
                entries = entries[:HISTORY_MAX]
                _save_history(entries)
            body = json.dumps({"history": entries}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self._no_store()
            self.end_headers()
            self.wfile.write(body)
            return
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
