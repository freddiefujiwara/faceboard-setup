#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
npm test
bash tests/setup.sh
bash tests/japanese-osk.sh
bash tests/tab-focus.sh
npm run test:pack
