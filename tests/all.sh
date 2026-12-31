#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
npm test
python3 -B tests/capabilities-test.py
bash tests/voice-package.sh
bash tests/bootstrap.sh
python3 -B tests/desktop-install-test.py
bash tests/setup.sh
bash tests/japanese-osk.sh
bash tests/tab-focus.sh
python3 -B tests/voice-provider-test.py
python3 -B tests/device-settings-test.py
python3 -B tests/update-inventory-test.py
python3 -B tests/update-apply-test.py
python3 -B tests/settings-controller-mode-test.py
python3 -B tests/desktop-controls-test.py
python3 -B tests/desktop-taskbar-test.py
python3 -B tests/desktop-osk-auto-test.py
python3 -B tests/osk-launch-test.py
python3 -B tests/chromium-system-frame-test.py
python3 -B tests/device-audit-test.py
python3 -B tests/device-audit.py --help
npm run test:pack
