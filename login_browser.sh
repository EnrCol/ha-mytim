#!/bin/sh
set -eu
umask 077
exec 9>"$HOME/session.lock"
flock -n 9
x11vnc -display "$DISPLAY" -auth "$XAUTHORITY" -localhost -no6 -listen 127.0.0.1 \
    -rfbport 5901 -forever -shared -quiet 9>&- >/dev/null 2>&1 &
websockify --web /usr/share/novnc 127.0.0.1:6081 127.0.0.1:5901 9>&- >/dev/null 2>&1 &
exec /usr/bin/chromium --no-first-run --no-default-browser-check --lang=it \
    --window-size=1280,850 --user-data-dir="$HOME/chromium" https://mytim.tim.it/
