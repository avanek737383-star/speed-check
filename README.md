# Speed Check

Ad-free, account-free speed test — a personal replacement for the Ookla
Speedtest app, living in the Service Launcher fleet on the NUC.

It measures this device's current connection (Wi-Fi, cellular, campus)
against Cloudflare's nearest edge, entirely in the browser: ping, jitter,
download, upload with a live tachometer dial (same Auto Meter style as
the Decibel Meter). Internet-only for now (Andrew, Dec 17, 2026); the
server's `/api/ping`, `/api/down`, `/api/up` endpoints remain but no
longer have a UI toggle.

History is persistent server-side on the NUC (`history.json`, last 5000
tests, `/api/history`), so every device sees the same recent tests like
the Speedtest app; pre-v2.4 localStorage entries migrate up once. Each
result carries a device identifier (stable per-browser id + platform
label) and, when location permission is granted, coordinates; history
can be filtered by year and device with an average summary. Speed and
video results keep separate histories in their own tabs. Location is
requested on entry (with an "Enable location" button in the top row as
the gesture fallback, since an embedded iOS window may not be allowed
to prompt). No ads, no tracking, no account.

## Run

`python3 server.py` (PORT env, default 8115). On the NUC it runs as the
OpenRC service `speed-check`, exposed tailnet-only via Tailscale Serve
on port 8474.

Version: see `VERSION`.

## v2.8.1 (Jan 1, 2027)

- Landscape grid rework (Andrew's screenshots): Total Tests, Data
  Used, Avg and Best move to the right-hand side, where every card
  shares the same two column widths and card height as
  Download/Upload, Ping/Jitter and Data This Test. Location
  integrates into the tabs row at the same height instead of
  floating as an orphan pill. Recent Tests reorganizes by device:
  a section per device (count, averages, data) with clear columns
  for date, download, upload, ping, jitter, data and location;
  year/device filters preserved. Portrait stays one column.

## v2.7.0 (Dec 27, 2026)

- Real video test (Andrew's screenshots: the Video tab never played a
  video, the tachometer and speed stats/recent tests showed there, and
  the inferred quality was not a playback test). The Video tab is now
  its own view -- no tachometer, no speed stat cards/strip, only video
  history -- with a real player that climbs 144p → 240p → 360p → 480p
  → 720p → 1080p → 1440p → 2160p (4K), playing an actual encoded clip
  per rung streamed from the NUC (`/video/<rung>.mp4`, Range/206
  support, `/api/video-manifest`), and stops at the first rung that
  buffers. A rung passes only if it plays smooth (whole clip buffered
  ahead, or to the end with ≤0.75s of stalls); the overlay shows the
  current resolution, progress %, measured Mbps, buffered-ahead
  seconds, and data used so far. Clips are 6s muted test patterns at
  realistic streaming bitrates (0.3–25 Mbps), generated once by
  `tools/generate-video-ladder.sh` into `public/video/` (gitignored,
  ~48 MB total; the server regenerates missing clips in the background
  on startup when ffmpeg is present). Max data per run is the full
  ladder (~48 MB) and the UI states it before starting; a failed
  rung's download is stopped immediately. Note this measures the
  device's path to the NUC (LAN/tailnet), which is the honest label
  shown in the UI. Video history rows carry quality + per-rung
  ✓/✗; `/api/stats` adds `bestVideoQuality`/`videoDataBytes`.
- App-ified top-hat (Andrew): the "Speed Check" header row is gone on
  desktop and phone. The tabs row is now the top row, aligned with the
  Aero Awake sun (safe-area + 28px top padding, 52px of room left on
  the right for the sun).
- Location on entry (Andrew: no prompt appeared): the page checks the
  Permissions API and requests geolocation on load (granted or prompt
  state; plain request where the API is missing), caches the fix for
  results and Edge Ping distances, and keeps a clear "📍 Enable
  location" button in the top row as the user-gesture path. Denial is
  handled gracefully with an explanatory note; inside the Aero iframe
  iOS may still refuse to prompt, in which case the note says to grant
  it once in the browser directly.

## v2.6.0 (Dec 26, 2026)

- Equal legs, really (Andrew): download ended in ~3s while upload ran
  ~7s because the 240MB download cap stopped a fast link early. Both
  legs now run the full 8 seconds; caps are runaway-safety only. A
  gigabit leg moves roughly a gigabyte, so every result shows data used.
- Video test tab (like the Speedtest app): 8s sustained download, 30%
  headroom, highest streamable quality (360p-4K ladder).
- Edge Ping tab: browse 13 edge points (home NUC, Cloudflare, AWS
  regions worldwide), tap to ping, see ms, distance, and equivalent
  mph there-and-back.
- Data accounting: bytes per test stored, summed above history and in
  the early stats strip (total tests, total data, avg/best download),
  refreshed on every load. `/api/stats` serves the same aggregates for
  the portfolio project entry. History rows are cards now.

## v2.5.2 (Dec 25, 2026)

- Dial spacing fixed (Andrew): the old labels (0, 1, 5, 10, 25, 50,
  100, 250, 500, 1000) on a plain log scale sat at wildly uneven gaps
  (about 24-43 degrees). Majors are now the classic 1-2-5 sequence
  (0, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000), every one exactly
  27 degrees from its neighbours, with one minor tick midway between
  each pair. The needle interpolates logarithmically between majors
  (linear 0-1), so readings still land true against the labels.
  Orange zone now starts at 200, red at 500.

## v2.5.1 (Dec 24, 2026)

- Favicon: red gauge-and-lightning icon matching the MyApps Speed Check
  launcher (favicon.ico + 32/64 PNG + 180 apple-touch-icon), so browser
  tabs and home-screen bookmarks carry the same mark.

## v2.5.0 (Dec 24, 2026)
- Balanced legs + device/location history (Andrew): download and upload
  now share one 8s clock with proportional caps (240MB down / 120MB up)
  instead of 10s/220MB vs 12s/150MB, which made upload feel way longer
  on asymmetric links. History cap raised 100 -> 5000 for years of
  results; each entry stores a device identifier (stable id + label
  like "iPhone Safari") and coordinates when the location prompt on GO
  is granted (non-blocking, denial saves without them). History UI
  filters by year and device with count/average summary, newest 50 shown.

## v2.4.0 (Dec 23, 2026)
- Persistent history + needle fade fix (Andrew): recent tests now live
  server-side on the NUC (`/api/history`, validated, deduped, capped at
  100, shown 20) instead of only in one browser's localStorage for the
  session; existing local entries migrate up once. The finish no longer
  jumps the needle back up to the download number and turns it green
  before dropping to 0 -- it fades to 0 straight from the end-of-upload
  position, staying upload-purple until it rests red at 0.

## v2.3.0 (Dec 17, 2026)
- Title level with Awake/X, Internet-only, Wi-Fi icon (Andrew): embedded
  mode no longer pushes the page 84px down, so the 🛜 Speed Check title
  sits on the same row as the launcher's floating Awake/X. The
  Internet/Home NUC toggle is removed -- tests always run against
  Cloudflare's edge. Rocket emoji replaced with 🛜 (the rocket is the
  Service Launcher hub's own icon).

## v2.2.3 (Dec 17, 2026)
- Scroll/format fix (Andrew: formatting mess, scroll broken): removed
  html,body{height:100%} + body scroll-container lock (the Charades
  bug -- iOS will not touch-scroll it inside the launcher iframe, so
  stats/history were unreachable); document scrolls now. Dial compacted
  350->308px and paddings tightened so dial+GO+stats fit one phone
  screen, history below the fold.

## v2.2.2 (Dec 17, 2026)
- Cache fix (Andrew: old UI after reopening launcher): static page now
  sends Cache-Control: no-cache, must-revalidate instead of bare
  Last-Modified, so Safari revalidates every open (304 when unchanged)
  and updates appear without clearing cache/cookies. Launcher also
  cache-busts the iframe URL per open to bypass already-cached copies.

## v2.2.1 (Dec 17, 2026)

After the test finishes the needle holds the download result for a beat,
then falls slowly back to 0 like Ookla (digital readout counts down with
it, needle returns to red at rest) instead of parking there forever.

## v2.2.0 (Dec 17, 2026)

Andrew's library run (116 down / 122 up): the long disclaimer paragraph
at the bottom is gone, the green Done pill no longer duplicates the stat
cards below it (phase pill hides when done), the needle falls back to 0
for a beat between download and upload like Ookla, the needle itself
turns green for download and purple for upload (not just the digital
readout), and the upload leg runs longer - its 30MB byte cap was ending
a 122 Mbps upload in about 2 seconds; now 12s / 150MB cap.

## v2.1.0 (Dec 17, 2026)

Andrew's bus run: needle swung high / way low / middle, no clear
download-to-upload switch, and it parked at 255 after a 538 Mbps
download. Fixes: stronger EMA needle smoothing (alpha 0.16, 2-second
rate window), final results snap exactly (parking lands on the real
download number), phase banner moved above the dial at full width
with arrow + color (green downloading, purple uploading, digital
readout tinted to match), and embedded-in-launcher top padding so
the mode buttons clear the floating Awake/X row.

## v2.0.0 (Dec 15, 2026)

Andrew's first real run vs the Ookla app, phone unmoved: 87.7 down /
1.9 up / ping 74 / jitter 55 here vs 357 / 2.88 / 20 / 5 in Ookla.
Real bugs found and fixed:

- **Jitter was computed after sorting** the ping samples, destroying
  their order; it is now the mean change between consecutive samples.
- **Ping included setup cost**: the first sample carried the TLS
  handshake and radio wake-up. Three warm-up samples are now
  discarded; ping is the median of 20 warmed-up samples. It still
  reads higher than a native ping - it is an HTTPS request to
  Cloudflare, not an ICMP echo to a nearby Ookla server.
- **Download was starved**: 4 workers ramping 1MB chunks and a flat
  8s average that included the ramp. Now 8 workers, 25MB chunks
  (Cloudflare's max) from the start, result = 75th percentile of
  1-second window rates after a 1.5s warm-up (sustained near-peak).
- **Upload lost in-flight bytes**: bytes counted only after each
  whole POST finished. Now 6 workers counted live via XHR upload
  progress events.
- Early stop at a byte cap (220MB down / 30MB up) so a fast link
  does not burn hundreds of MB; in-flight requests are aborted.
- **Tachometer redesign** like the Decibel Meter: bezel, white face,
  red needle easing toward the live rate, digital window, zone pill
  (readable in both themes). Log scale 0-1000 Mbps. The needle parks
  on the download result when done instead of the tiny upload value.
- Formatting: whole numbers at >=100 Mbps, one decimal 10-100, two
  decimals under 10, whole-ms ping/jitter. Header/mode buttons clear
  the launcher Awake/X row; page is its own scroll container.

Honest limit: a browser test still will not match native Ookla on
fast 5G - Ookla opens many connections to its own nearby server,
Safari multiplexes this over far fewer connections to Cloudflare.
Expect closer and steadier, not identical.
