#!/bin/bash
set -e
cd "$(dirname "$0")"
command -v node >/dev/null || { echo 'Install Node.js 22+ first.'; exit 1; }
command -v python3 >/dev/null || { echo 'Install Python 3.11+ first.'; exit 1; }
if [ ! -d node_modules ]; then npm install --no-audit --no-fund; fi
npm run build
export AXIS_HOST=127.0.0.1 AXIS_SECURE_COOKIE=0
printf '\nOpen http://127.0.0.1:8080\n'
exec python3 server.py
