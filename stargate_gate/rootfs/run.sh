#!/usr/bin/with-contenv sh
# Home Assistant add-on entry point.
echo "[stargate] starting gate…"
exec python3 -u /app/server.py
