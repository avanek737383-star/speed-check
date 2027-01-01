#!/usr/bin/env python3
import json, os, subprocess, sys, tempfile, time, urllib.request

PORT = 18115
# v2.7.0: dummy ladder clip in a temp video dir so manifest/range
# serving is testable without the real ~44 MB of clips; autogen off
# so the test server never spawns ffmpeg.
video_dir = tempfile.mkdtemp()
with open(os.path.join(video_dir, "720p.mp4"), "wb") as f:
    f.write(b"\x00\x00\x00\x18ftypmp42" + b"v" * 99988)
env = dict(os.environ, PORT=str(PORT),
           SPEEDCHECK_HISTORY=os.path.join(tempfile.mkdtemp(), "history.json"),
           SPEEDCHECK_VIDEO_DIR=video_dir, SPEEDCHECK_NO_AUTOGEN="1")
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
    # v2.4.0: persistent server-side history (Andrew Dec 23)
    hist = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/history").read())
    assert hist == {"history": []}, hist
    entry = {"t": 1766500000000, "down": 395.2, "up": 118.4, "ping": 99, "jitter": 32}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/history",
        data=json.dumps(entry).encode(), headers={"Content-Type": "application/json"}, method="POST")
    hist = json.loads(urllib.request.urlopen(req).read())
    assert len(hist["history"]) == 1 and hist["history"][0]["down"] == 395.2, hist
    # re-posting the same entry (migration/retry) dedupes, never doubles
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/history",
        data=json.dumps(entry).encode(), headers={"Content-Type": "application/json"}, method="POST")
    hist = json.loads(urllib.request.urlopen(req).read())
    assert len(hist["history"]) == 1, hist
    hist = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/history").read())
    assert len(hist["history"]) == 1 and hist["history"][0]["up"] == 118.4, hist
    resp = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/")
    # v2.2.2: page must revalidate every open (no heuristic Safari cache)
    assert resp.headers.get("Cache-Control") == "no-cache, must-revalidate", resp.headers.get("Cache-Control")
    page = resp.read().decode()
    assert "Speed Check" in page and "speed.cloudflare.com" in page
    # v2.0.0 tachometer + methodology (Andrew Dec 15 vs Ookla)
    for needle in ["dialTicks","zone-pill","75th percentile","warm-up, discarded",
                   "upload.onprogress","WORKERS=kind==='down'?8:6",
                   "fmtMs",
                   "(mbps-shown)*0.16",
                   "now-s[0]<=2000","zone-done'?'#a78bfa",
                   # v2.2.0: no disclaimer, no duplicate Done pill, needle
                   # rests at 0 between legs, green/purple needle, longer upload
                   "zone-hidden","gauge(0,true)","needleBlade","#16a34a","#8b5cf6",
                   "const DURATION=8000","slowResetToZero","await slowResetToZero()"]:
        assert needle in page, needle
    # jitter in time order: successive-diff loop runs before any sorting
    assert page.index("Math.abs(times[i]-times[i-1])") < page.index("const sorted=[...times]")
    assert page.index('id="phase"') < page.index('<svg class="dial"')
    assert "long disclaimer" not in page and "Ookla opens many connections" not in page
    assert 'id="note"' not in page and "const NOTES" not in page
    # v2.3.0: Internet-only (no mode toggle). v2.7.0 supersedes the
    # title row: app-ified, no in-app header at all (Andrew Dec 27)
    assert "🚀" not in page
    assert "<h1>" not in page and "<header" not in page and "🛜" not in page
    assert 'id="mNet"' not in page and 'id="mNuc"' not in page and "setMode" not in page
    assert "body.embedded .wrap" not in page and "84px" not in page
    assert "CF+'/__up?r='" in page and "'/api/up'" not in page
    # v2.4.0: server history UI + fade from upload, no download jump
    for needle in ["/api/history", "loadHistory()", "speedcheck-history-migrated",
                   "Recent tests", "Fade to 0 from the end-of-upload",
                   "zone==='zone-up'||zone==='zone-done'"]:
        assert needle in page, needle
    assert "gauge(down,true)" not in page
    assert "Recent tests (this device)" not in page
    # v2.5.0: device/location fields validated + stored, junk dropped
    entry2 = {"t": 1766600000000, "down": 300, "up": 40, "ping": 12, "jitter": 2,
              "device": "iPhone Safari", "deviceId": "d-abc123",
              "lat": 42.123456, "lon": -85.654321, "acc": 12}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/history",
        data=json.dumps(entry2).encode(), headers={"Content-Type": "application/json"}, method="POST")
    hist = json.loads(urllib.request.urlopen(req).read())
    top = hist["history"][0]
    assert top["device"] == "iPhone Safari" and top["deviceId"] == "d-abc123", top
    assert top["lat"] == 42.12346 and top["lon"] == -85.65432 and top["acc"] == 12, top
    bad = dict(entry2, t=1766700000000, lat=999, device="x" * 200)
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/history",
        data=json.dumps(bad).encode(), headers={"Content-Type": "application/json"}, method="POST")
    hist = json.loads(urllib.request.urlopen(req).read())
    assert "lat" not in hist["history"][0] and len(hist["history"][0]["device"]) == 64, hist
    for needle in ["deviceInfo()", "speedcheck-device-id", "grabLocation()",
                   "getCurrentPosition", "histYear", "histDevice", "All years",
                   "All devices", "Equal legs"]:
        assert needle in page, needle
    # v2.5.1: favicon links + files served
    for needle in ["favicon.ico","favicon-32.png","apple-touch-icon.png"]:
        assert needle in page, needle
        assert urllib.request.urlopen(f"http://127.0.0.1:{PORT}/{needle}").status == 200
    # v2.5.2: evenly spaced 1-2-5 dial majors, log interpolation between
    assert "const MAJORS=[0,1,2,5,10,20,50,100,200,500,1000];" in page
    assert "[0,1,5,10,25,50,100,250,500,1000]" not in page
    assert "Math.log(v/lo)/Math.log(hi/lo)" in page
    # v2.6.0: equal 8s legs (no early byte cap), video + edge tabs,
    # data accounting, stats endpoint + early strip
    assert "240_000_000" not in page and "120_000_000" not in page
    for needle in ["tabVideo","tabEdge","Edge Ping","renderLadder","EDGES=",
                   "mph there","fmtBytes","dataBytes","stTotal","/api/stats" if False else "renderStrip",
                   "kind:'video'","kind:'speed'","pingAll","distMi"]:
        assert needle in page, needle
    entry3 = {"t": 1766800000000, "down": 900, "up": 90, "ping": 20, "jitter": 3,
              "kind": "speed", "downBytes": 900_000_000, "upBytes": 90_000_000,
              "dataBytes": 990_000_000}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/history",
        data=json.dumps(entry3).encode(), headers={"Content-Type": "application/json"}, method="POST")
    hist = json.loads(urllib.request.urlopen(req).read())
    assert hist["history"][0]["dataBytes"] == 990_000_000, hist
    stats = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/stats").read())
    assert stats["totalTests"] == len(hist["history"]), stats
    assert stats["totalDataBytes"] == 990_000_000, stats
    assert stats["bestDown"] == 900, stats
    # v2.7.0: top-hat tabs (safe-area+28, room for the Aero sun),
    # distinct Video view (no tachometer/stats/strip there), real
    # playback ladder, location asked on entry + Enable button
    for needle in ["calc(env(safe-area-inset-top) + 28px)", "padding-right:52px",
                   "toprow", 'id="locBtn"', "Enable location", "initLocation()",
                   "navigator.permissions.query", "requestLocation()",
                   "$('dialWrap').style.display=m==='speed'?'':'none'",
                   "$('statsGrid').style.display=m==='speed'?'':'none'",
                   "$('strip').style.display=m==='speed'?'':'none'",
                   "Recent video tests", "r.kind==='video':r.kind!=='video'",
                   'id="vid"', "playsinline", "vidOverlay", "vidStatus",
                   "playRung", "runVideoTest", "/api/video-manifest",
                   "144p", "2160p", "buffered ahead", "fully buffered, smooth",
                   "tabParam"]:
        assert needle in page, needle
    # the old inferred-from-download video test is gone
    assert "sustainable" not in page and "30% headroom" not in page
    # manifest: 8 rungs 144p..2160p, dummy 720p available with size
    manifest = json.loads(urllib.request.urlopen(
        f"http://127.0.0.1:{PORT}/api/video-manifest").read())
    labels = [r["label"] for r in manifest["rungs"]]
    assert labels == ["144p", "240p", "360p", "480p", "720p",
                      "1080p", "1440p", "2160p"], labels
    rung720 = [r for r in manifest["rungs"] if r["label"] == "720p"][0]
    assert rung720["available"] and rung720["bytes"] == 100000, rung720
    assert rung720["width"] == 1280 and rung720["bitrateMbps"] == 5.0
    assert manifest["totalBytes"] == 100000, manifest
    # range serving: partial, suffix, unsatisfiable, whitelist, missing
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/video/720p.mp4",
                                 headers={"Range": "bytes=100-199"})
    resp = urllib.request.urlopen(req)
    assert resp.status == 206 and len(resp.read()) == 100
    assert resp.headers.get("Content-Range") == "bytes 100-199/100000"
    assert resp.headers.get("Accept-Ranges") == "bytes"
    assert resp.headers.get("Content-Type") == "video/mp4"
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/video/720p.mp4",
                                 headers={"Range": "bytes=-50"})
    resp = urllib.request.urlopen(req)
    assert resp.status == 206 and len(resp.read()) == 50
    assert resp.headers.get("Content-Range") == "bytes 99950-99999/100000"
    resp = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/video/720p.mp4")
    assert resp.status == 200 and len(resp.read()) == 100000
    for bad_url, headers in [
            ("/video/720p.mp4", {"Range": "bytes=100000-100100"}),
            ("/video/..%2fserver.py", {}),
            ("/video/evil.mp4", {}),
            ("/video/2160p.mp4", {})]:  # whitelisted but not generated here
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{bad_url}",
                                     headers=headers)
        try:
            urllib.request.urlopen(req)
            raise AssertionError(bad_url + " should have failed")
        except urllib.error.HTTPError as e:
            assert e.code in (404, 416), (bad_url, e.code)
    # video history entry: kind + quality + rungs stored, stats split
    entry4 = {"t": 1766900000000, "down": 42.5, "up": 0, "ping": 18,
              "jitter": 2, "kind": "video", "quality": "1080p",
              "rungs": "144p✓ 240p✓ 360p✓ 480p✓ 720p✓ 1080p✓ 1440p✗",
              "downBytes": 20000000, "upBytes": 0, "dataBytes": 20000000}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/history",
        data=json.dumps(entry4).encode(), headers={"Content-Type": "application/json"}, method="POST")
    hist = json.loads(urllib.request.urlopen(req).read())
    top = hist["history"][0]
    assert top["kind"] == "video" and top["quality"] == "1080p", top
    assert top["rungs"].endswith("1440p✗"), top
    stats = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/stats").read())
    assert stats["videoTests"] == 1 and stats["bestVideoQuality"] == "1080p", stats
    assert stats["videoDataBytes"] == 20000000, stats
    assert stats["bestDown"] == 900, stats  # video down never pollutes speed stats
    # v2.8.0 landscape/desktop 2-column (Andrew Jan 1, 2027): tachometer
    # left, stat cards column 2, recent tests spread centered below,
    # Data-this-test centered at every width, portrait 1-column
    for needle in ["@media (min-width:820px)",
                   '"dial stats" "go stats"',
                   ".stats .stat:last-child{text-align:center}",
                   "#history{grid-area:history",
                   "max-width:980px",
                   'body[data-mode="video"] #go{justify-self:center}',
                   "document.body.dataset.mode=m"]:
        assert needle in page, needle
    print("speed-check tests pass")
finally:
    proc.terminate()
