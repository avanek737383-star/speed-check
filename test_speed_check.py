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
    resp = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/")
    # v2.2.2: page must revalidate every open (no heuristic Safari cache)
    assert resp.headers.get("Cache-Control") == "no-cache, must-revalidate", resp.headers.get("Cache-Control")
    page = resp.read().decode()
    assert "Speed Check" in page and "speed.cloudflare.com" in page
    # v2.0.0 tachometer + methodology (Andrew Dec 15 vs Ookla)
    for needle in ["dialTicks","zone-pill","75th percentile","warm-up, discarded",
                   "upload.onprogress","WORKERS=kind==='down'?8:6","220_000_000",
                   "fmtMs","max-width:calc(100% - 218px)",
                   "(mbps-shown)*0.16","gauge(down,true)",
                   "now-s[0]<=2000","zone-up'?'#a78bfa",
                   # v2.2.0: no disclaimer, no duplicate Done pill, needle
                   # rests at 0 between legs, green/purple needle, longer upload
                   "zone-hidden","gauge(0,true)","needleBlade","#16a34a","#8b5cf6",
                   "150_000_000","kind==='down'?10000:12000","slowResetToZero","await slowResetToZero()"]:
        assert needle in page, needle
    # jitter in time order: successive-diff loop runs before any sorting
    assert page.index("Math.abs(times[i]-times[i-1])") < page.index("const sorted=[...times]")
    assert page.index('id="phase"') < page.index('<svg class="dial"')
    assert "long disclaimer" not in page and "Ookla opens many connections" not in page
    assert 'id="note"' not in page and "const NOTES" not in page
    # v2.3.0: title level with Awake/X (no embedded push-down), Internet-only
    # (no mode toggle), Wi-Fi emoji instead of the hub's rocket
    assert "🛜" in page and "🚀" not in page
    assert 'id="mNet"' not in page and 'id="mNuc"' not in page and "setMode" not in page
    assert "body.embedded .wrap" not in page and "84px" not in page
    assert "CF+'/__up?r='" in page and "'/api/up'" not in page
    print("speed-check tests pass")
finally:
    proc.terminate()
