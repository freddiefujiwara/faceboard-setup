#!/usr/bin/env bash
# Package-manager and systemd boundaries are simulated in this CI test;
# the installer itself writes real files to a temporary home.
set -euo pipefail
umask 002
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp/home" XDG_CONFIG_HOME="$tmp/home/.config"
export DESKTOP_TEST_DIR="$tmp"
unset WAYLAND_DISPLAY XDG_CURRENT_DESKTOP
mkdir -p "$HOME/.config/systemd/user" "$tmp/bin"
cat > "$HOME/.config/systemd/user/faceboard.service" <<'UNIT'
[Service]
WorkingDirectory=%h/.local/share/faceboard-app/app
ExecStart=%h/.local/bin/mise exec node@24.24.0 -- %h/.local/share/faceboard-app/app/node_modules/.bin/faceboard serve --port 2525 --settings-command %h/.local/share/faceboard-app/app/node_modules/faceboard-setup/common/pending/settings/faceboard-settings --browser-profile-dir %h/snap/chromium/common/faceboard-kiosk --browser-profile-dir %h/snap/chromium/common/faceboard-manual
UNIT
export PATH="$tmp/bin:$PATH"
cat > "$tmp/bin/systemctl" <<'SH'
#!/bin/bash
set -eu
printf '%s\n' "$*" >> "$DESKTOP_TEST_DIR/systemctl.log"
[[ "$1" == --user ]]
case "$2" in
  show) echo not-found ;;
  daemon-reload|restart) ;;
  *) exit 2 ;;
esac
SH
cat > "$tmp/bin/curl" <<'SH'
#!/bin/bash
case "${*: -1}" in
  */overlay) echo '{"buttons":[]}' ;;
  */health) echo '{"ok":true}' ;;
  *) exit 2 ;;
esac
SH
cat > "$tmp/bin/snap" <<'SH'
#!/bin/bash
case "$*" in
  'list chromium') [[ -f "$DESKTOP_TEST_DIR/chromium" ]] ;;
  'wait system seed.loaded') exit 0 ;;
  *) exit 2 ;;
esac
SH
cat > "$tmp/bin/sudo" <<'SH'
#!/bin/bash
set -eu
echo "$*" >> "$DESKTOP_TEST_DIR/admin.log"
case "$1 $2" in
  'apt-get update') ;;
  'apt-get install')
    shift 2
    for a in "$@"; do
      case "$a" in
        --no-install-recommends|-y) ;;
        labwc|waybar|foot)
          printf '#!/bin/sh\nexit 0\n' > "$DESKTOP_TEST_DIR/bin/$a"
          chmod +x "$DESKTOP_TEST_DIR/bin/$a"
          ;;
        *) exit 2 ;;
      esac
    done
    ;;
  'snap install') [[ "$3" == chromium ]]; touch "$DESKTOP_TEST_DIR/chromium" ;;
  *) exit 2 ;;
esac
SH
chmod +x "$tmp/bin/"*
node bin/faceboard-setup.mjs desktop | grep -q 'Labwc, Waybar'
test ! -e "$tmp/admin.log"
test ! -e "$HOME/.config/labwc"
if node bin/faceboard-setup.mjs desktop --apply extra; then exit 1; fi
cp "$HOME/.config/systemd/user/faceboard.service" "$tmp/before"
node bin/faceboard-setup.mjs desktop --apply
cmp "$tmp/before" "$HOME/.config/systemd/user/faceboard.service"
grep -q 'snap install chromium' "$tmp/admin.log"
grep -q 'FACEBOARD_SETTINGS_KIOSK_READY=1' "$HOME/.config/systemd/user/faceboard.service.d/40-desktop.conf"
test -x "$HOME/.config/labwc/autostart"
cat > "$tmp/expected-theme" <<'THEME'
window.button.width: 44
window.button.height: 44
window.button.spacing: 6
window.titlebar.padding.width: 4
THEME
cmp "$tmp/expected-theme" "$HOME/.config/labwc/themerc-override"
test -f "$HOME/.config/faceboard/waybar/config.json"
[[ "$(stat -c %a "$HOME/.config/faceboard")" == 700 ]]
[[ "$(cat "$HOME/.config/faceboard/kiosk-mode.json")" == '{"kiosk":true}' ]]
if node bin/faceboard-setup.mjs desktop --apply; then exit 1; fi
test "$(grep -c 'snap install chromium' "$tmp/admin.log")" == 1
echo 'Desktop installer checks passed.'
