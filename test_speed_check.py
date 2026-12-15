#!/usr/bin/env python3
import os, subprocess, sys, time, urllib.request

PORT = 18115
env = dict(os.environ, PORT=str(PORT))
proc = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(__file__), "server.py")], env=env)
try:
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=1)
            break
        except Exception:
            time.sleep(0.1)
    health = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health").read().decode()
    assert '"status":"ok"' in health, health
    assert urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping").read() == b"pong"
    data = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/down?bytes=123456").read()
    assert len(data) == 123456, len(data)
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/up", data=b"x" * 50000, method="POST")
    assert urllib.request.urlopen(req).read() == b"50000"
    page = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/").read().decode()
    assert "Speed Check" in page and "speed.cloudflare.com" in page
    print("speed-check tests pass")
finally:
    proc.terminate()
