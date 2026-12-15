# Speed Check

Ad-free, account-free speed test — a personal replacement for the Ookla
Speedtest app, living in the Service Launcher fleet on the NUC.

- **Internet mode** measures this device's current connection (Wi-Fi,
  cellular, campus) against Cloudflare's nearest edge, entirely in the
  browser: ping, jitter, download, upload with a live gauge.
- **Home NUC mode** measures the device↔NUC link (LAN at home, Tailscale
  path away) using this server's `/api/ping`, `/api/down`, `/api/up`
  endpoints.

History is kept in the browser's localStorage on the testing device only.
No ads, no tracking, no account.

## Run

`python3 server.py` (PORT env, default 8115). On the NUC it runs as the
OpenRC service `speed-check`, exposed tailnet-only via Tailscale Serve
on port 8474.

Version: see `VERSION`.
