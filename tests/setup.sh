#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash -n setup.sh
sh -n devices/surface-go2/pending/surface-web-open
sh -n devices/surface-go2/pending/faceboard-kiosk
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
HOME="$tmp" ./setup.sh surface-go2 --dry-run
test -z "$(ls -A "$tmp")"
if HOME="$tmp" ./setup.sh thinkpad; then exit 1; fi
if HOME="$tmp" ./setup.sh invalid; then exit 1; fi
if [[ $(id -u) != 0 ]]; then
  HOME="$tmp" ./setup.sh surface-go2 --apply
  cmp common/home/.config/systemd/user/faceboard.service "$tmp/.config/systemd/user/faceboard.service"
  cfg="$tmp/.config/pipewire/pipewire.conf.d/70-surface-buffer.conf"
  grep -q 'default.clock.quantum = 2048' "$cfg"
  printf 'example old setting\n' > "$cfg"
  HOME="$tmp" ./setup.sh surface-go2 --apply
  find "$tmp"/.faceboard-setup-backup-* -name 70-surface-buffer.conf -exec grep -q 'example old setting' {} \;
fi
bash -n devices/surface-go2/pending/restore-boot-session
bash tests/boot-session.sh
node --test tests/kiosk-tuning.mjs
bash -n common/pending/faceboard-volume-notice
bash tests/volume-notice.sh
python3 -B tests/volume-wake.py
bash -n devices/surface-go2/pending/labwc-portal/apply.sh
bash tests/labwc-portal.sh
python3 -B tests/settings-controller-mode-test.py
python3 -B tests/chromium-system-frame-test.py

python3 -B tests/voice-provider-test.py
bash -n common/voice/install.sh
