#!/bin/sh
# Generate the Speed Check video-test ladder clips (v2.7.0, Andrew
# Dec 27 2026: the Video tab must actually play video at escalating
# resolutions, not infer quality from a download number).
#
# One real encoded MP4 per rung: a moving test pattern (testsrc2 has a
# running timer/counters, so playback vs buffering is visible) with the
# resolution burned in, encoded at a realistic adaptive-streaming
# bitrate for that resolution. 6 seconds each, no audio (the player is
# muted), faststart so playback can begin before the file arrives.
# Total ladder is ~48 MB; the client stops at the first rung that
# buffers, so a slow link never downloads the big clips.
#
# Clips are generated once on the NUC and gitignored (48 MB of binaries
# does not belong in the repo). server.py also runs this in the
# background on startup if clips are missing and ffmpeg is present.
# Usage: generate-video-ladder.sh [output-dir]
set -eu
OUT="${1:-$(dirname "$0")/../public/video}"
mkdir -p "$OUT"
FONT=""
for f in /usr/share/fonts/dejavu/DejaVuSans-Bold.ttf \
         /usr/share/fonts/noto/NotoSans-Bold.ttf \
         /usr/share/fonts/opensans/OpenSans-Bold.ttf; do
  [ -f "$f" ] && FONT="$f" && break
done

# label width height bitrate-kbps
RUNGS="
144p 256 144 300
240p 426 240 700
360p 640 360 1000
480p 854 480 2500
720p 1280 720 5000
1080p 1920 1080 8000
1440p 2560 1440 16000
2160p 3840 2160 25000
"
echo "$RUNGS" | while read -r label w h kbps; do
  [ -n "$label" ] || continue
  file="$OUT/$label.mp4"
  if [ -s "$file" ]; then echo "keep $file"; continue; fi
  echo "encode $label ${w}x${h} @ ${kbps}kbps"
  draw=""
  if [ -n "$FONT" ]; then
    fs=$((h / 6)); [ "$fs" -lt 14 ] && fs=14
    draw=",drawtext=fontfile=$FONT:text='$label ${w}x${h}':fontsize=$fs:fontcolor=white:borderw=2:bordercolor=black@0.7:box=1:boxcolor=black@0.45:boxborderw=10:x=(w-text_w)/2:y=(h-text_h)/2"
  fi
  # -nostdin is load-bearing: without it ffmpeg eats the rung list
  # from the pipe feeding this loop and mangles every later filename.
  ffmpeg -nostdin -hide_banner -loglevel error -y \
    -f lavfi -i "testsrc2=size=${w}x${h}:rate=30:duration=6" \
    -vf "format=yuv420p$draw" \
    -c:v libx264 -preset veryfast -profile:v high \
    -b:v "${kbps}k" -maxrate "${kbps}k" -bufsize "$((kbps * 2))k" \
    -g 60 -movflags +faststart -an "$file.tmp.mp4"
  mv "$file.tmp.mp4" "$file"
done
ls -lh "$OUT"
