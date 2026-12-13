#!/usr/bin/env bash
# Smart Campus launcher for macOS / Linux
cd "$(dirname "$0")" || exit 1
echo "Starting Smart Campus at http://127.0.0.1:8000/ (Ctrl+C to stop)"
( sleep 2; command -v open >/dev/null && open "http://127.0.0.1:8000/" || command -v xdg-open >/dev/null && xdg-open "http://127.0.0.1:8000/" ) >/dev/null 2>&1 &
exec python3 server.py
