#!/usr/bin/env python3
"""Speed Check — ad-free speed test service.

Serves the static page plus local test endpoints so the browser can
measure the device<->NUC link (LAN / Tailscale). The speed test runs
entirely in the browser against Cloudflare's edge; this server is not
involved in that measurement. The video test (v2.7.0) is the opposite:
it plays real encoded clips served from here, rung by rung, so it
measures this device's path to the NUC.
"""
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(ROOT, "public")
# Video ladder (Andrew Dec 27 2026): one real clip per resolution,
# generated once by tools/generate-video-ladder.sh (gitignored, ~44 MB
# total) and served with Range support so the browser streams it the
# way it would stream any video. Bitrates are realistic adaptive-
# streaming values; clips are 6 seconds, muted test pattern.
VIDEO_DIR = os.environ.get("SPEEDCHECK_VIDEO_DIR", os.path.join(PUBLIC, "video"))
VIDEO_DURATION = 6
VIDEO_RUNGS = [
    # label, width, height, bitrate Mbps
    ("144p", 256, 144, 0.3),
    ("240p", 426, 240, 0.7),
    ("360p", 640, 360, 1.0),
    ("480p", 854, 480, 2.5),
    ("720p", 1280, 720, 5.0),
    ("1080p", 1920, 1080, 8.0),
    ("1440p", 2560, 1440, 16.0),
    ("2160p", 3840, 2160, 25.0),
]
_VIDEO_FILES = {label + ".mp4" for label, *_ in VIDEO_RUNGS}


def _video_manifest():
    rungs = []
    for label, w, h, mbps in VIDEO_RUNGS:
        path = os.path.join(VIDEO_DIR, label + ".mp4")
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        rungs.append({
            "label": label, "width": w, "height": h,
            "bitrateMbps": mbps, "duration": VIDEO_DURATION,
            "url": "/video/" + label + ".mp4",
            "bytes": size, "available": size > 0,
        })
    return {"rungs": rungs,
            "totalBytes": sum(r["bytes"] for r in rungs if r["available"])}


def _ensure_videos_async():
    """Generate missing ladder clips once, in the background.

    No-op when the clips already exist (the normal case on the NUC),
    when ffmpeg is absent, or when SPEEDCHECK_NO_AUTOGEN is set (tests).
    """
    if os.environ.get("SPEEDCHECK_NO_AUTOGEN"):
        return
    def present(name):
        try:
            return os.path.getsize(os.path.join(VIDEO_DIR, name)) > 0
        except OSError:
            return False

    if all(present(f) for f in _VIDEO_FILES):
        return
    script = os.path.join(ROOT, "tools", "generate-video-ladder.sh")
    if not shutil.which("ffmpeg") or not os.path.exists(script):
        return

    def run():
        try:
            subprocess.run(["/bin/sh", script, VIDEO_DIR],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=1800)
        except Exception:
            pass

    threading.Thread(target=run, daemon=True).start()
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
    # v2.7.0: per-rung video outcome, e.g. "144p✓ 240p✓ 360p✗".
    rungs = raw.get("rungs")
    if isinstance(rungs, str) and rungs.strip():
        entry["rungs"] = "".join(c for c in rungs.strip()[:128] if c.isprintable())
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

    def _serve_video(self, name, head_only=False):
        """Serve one ladder clip with HTTP Range support (v2.7.0).

        Browsers stream <video> with range requests; without 206
        responses Safari in particular may refuse to play or may
        download the whole file before starting, which would fake the
        buffering behaviour this test exists to measure. Whitelist
        only -- no path traversal. no-store so every test run really
        re-downloads instead of replaying from cache.
        """
        if name not in _VIDEO_FILES:
            self.send_error(404)
            return
        path = os.path.join(VIDEO_DIR, name)
        try:
            size = os.path.getsize(path)
            f = open(path, "rb")
        except OSError:
            self.send_error(404)
            return
        start, end = 0, size - 1
        range_header = self.headers.get("Range", "")
        m = re.match(r"bytes=(\d*)-(\d*)$", range_header.strip())
        partial = False
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                if m.group(2):
                    end = min(int(m.group(2)), size - 1)
            else:  # suffix range: last N bytes
                start = max(0, size - int(m.group(2)))
            if start > end or start >= size:
                f.close()
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self._no_store()
                self.end_headers()
                return
            partial = True
        length = end - start + 1
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if partial:
            self.send_header("Content-Range",
                             "bytes %d-%d/%d" % (start, end, size))
        self._no_store()
        self.end_headers()
        if head_only:
            f.close()
            return
        try:
            f.seek(start)
            remaining = length
            while remaining > 0:
                piece = f.read(min(65536, remaining))
                if not piece:
                    break
                self.wfile.write(piece)
                remaining -= len(piece)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            f.close()

    def do_HEAD(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/video/"):
            self._serve_video(os.path.basename(parsed.path), head_only=True)
            return
        super().do_HEAD()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/video/"):
            self._serve_video(os.path.basename(parsed.path))
            return
        if parsed.path == "/api/video-manifest":
            body = json.dumps(_video_manifest()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self._no_store()
            self.end_headers()
            self.wfile.write(body)
            return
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
            video = [e for e in entries if e.get("kind") == "video"]
            def quality_num(e):
                m = re.match(r"(\d+)", e.get("quality") or "")
                return int(m.group(1)) if m else 0
            best_video = max(video, key=quality_num, default=None)
            stats = {
                "totalTests": len(entries),
                "speedTests": len(speed),
                "videoTests": len(video),
                "bestVideoQuality": (best_video.get("quality")
                                     if best_video and quality_num(best_video)
                                     else None),
                "videoDataBytes": sum(e.get("dataBytes", 0) for e in video),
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
    _ensure_videos_async()
    http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
