#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
node --test tests/osk-focus.mjs tests/tab-focus.mjs
python3 -B tests/focus-socket.py
python3 -B tests/real-tab-focus.py --help
