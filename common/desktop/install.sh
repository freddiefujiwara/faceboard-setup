#!/usr/bin/env bash
# Ubuntu desktop layer for the new common bootstrap only.
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd)"
mode="${1:---dry-run}"
[[ "$mode" == --dry-run || "$mode" == --apply ]] || exit 2
echo 'Desktop: Labwc, Waybar, foot, Chromium (Snap)'
echo 'Start Faceboard on Labwc login, kiosk by default.'
echo 'Keep the existing desktop, login policy and network unchanged.'
[[ "$mode" == --apply ]] || exit 0
fail() { echo "$*" >&2; exit 2; }
[[ $(id -u) != 0 ]] || fail 'Run as the desktop user.'
grep -qx 'ID=ubuntu' /etc/os-release || fail 'Ubuntu is required.'
[[ "${XDG_CONFIG_HOME:-$HOME/.config}" == "$HOME/.config" ]] || fail 'Use the default XDG config directory.'
python3 "$root/configure.py" check
for unit in faceboard-session-watch.service faceboard-kiosk.service faceboard-normal-browser.service faceboard-desktop-taskbar.service; do
  load=$(systemctl --user show "$unit" -p LoadState --value 2>/dev/null || true)
  [[ "$load" == not-found ]] || fail "Existing unit is unchanged: $unit"
done
curl -fsS --max-time 3 http://127.0.0.1:2525/overlay |
  python3 -c 'import json,sys; x=json.load(sys.stdin); assert not any(b.get("id")=="microphone" and b.get("label")=="×" for b in x["buttons"])' || fail 'Wait for Faceboard to be ready and finish any call.'
missing=()
for pkg in labwc waybar foot; do command -v "$pkg" >/dev/null || missing+=("$pkg"); done
command -v snap >/dev/null || missing+=(snapd)
if (( ${#missing[@]} )); then
  printf 'Ubuntu packages: %s\n' "${missing[*]}"
  sudo apt-get update
  sudo apt-get install --no-install-recommends -y "${missing[@]}"
fi
for pkg in labwc waybar foot snap; do command -v "$pkg" >/dev/null || fail "Missing package: $pkg"; done
if ! snap list chromium >/dev/null 2>&1; then
  timeout 180 snap wait system seed.loaded
  sudo snap install chromium
fi
snap list chromium >/dev/null
python3 "$root/configure.py" apply
rollback() {
  python3 "$root/configure.py" rollback || true
  systemctl --user daemon-reload || true
  systemctl --user restart faceboard.service || true
}
if ! systemctl --user daemon-reload || ! systemctl --user restart faceboard.service; then
  rollback
  fail 'Could not activate desktop settings.'
fi
ready=0
for i in {1..10}; do
  if curl -fsS --max-time 2 http://127.0.0.1:2525/health 2>/dev/null |
     python3 -c 'import json,sys; assert json.load(sys.stdin).get("ok") is True' 2>/dev/null; then ready=1; break; fi
  sleep 1
done
if [[ "$ready" == 0 ]]; then
  rollback
  fail 'Could not start Faceboard with desktop settings.'
fi
if [[ -n "${WAYLAND_DISPLAY:-}" && "${XDG_CURRENT_DESKTOP:-}" == *labwc* ]]; then
  bash "$HOME/.config/labwc/autostart"
  echo 'Faceboard desktop launch requested.'
else
  echo 'Choose Labwc at the next graphical login.'
fi
