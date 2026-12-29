#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source devices/surface-go2/pending/labwc-portal/apply.sh
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp/home" XDG_CURRENT_DESKTOP=labwc:wlroots XDG_CONFIG_HOME="$tmp/home/.config"
mkdir -p "$HOME" "$tmp/portals"
touch "$tmp/portals/"{gtk,gnome-keyring,gnome}.portal
portal_dir() { echo "$tmp/portals"; }
id() { echo 1000; }
main --dry-run
test -z "$(ls -A "$HOME")"
if XDG_CURRENT_DESKTOP=GNOME main --apply; then exit 1; fi
if XDG_CONFIG_HOME="$tmp/custom" main --apply; then exit 1; fi
main --apply
test -L "$HOME/.config/faceboard/portal-backends/gtk.portal"
test -L "$HOME/.config/faceboard/portal-backends/gnome-keyring.portal"
test ! -e "$HOME/.config/faceboard/portal-backends/gnome.portal"
grep -Fxq 'org.freedesktop.impl.portal.Inhibit=none' "$HOME/.config/xdg-desktop-portal/labwc-portals.conf"
main --apply
config="$HOME/.config/xdg-desktop-portal/labwc-portals.conf"
printf '# user edit\n' >> "$config"
if main --rollback; then exit 1; fi
cp "$root/labwc-portals.conf" "$config"
XDG_CURRENT_DESKTOP=GNOME main --rollback
test ! -e "$config"
test ! -e "$HOME/.config/faceboard/portal-backends"
test ! -e "$HOME/.config/systemd/user/xdg-desktop-portal.service.d/90-faceboard-labwc.conf"
printf 'existing settings\n' > "$config"
if main --apply; then exit 1; fi
grep -Fxq 'existing settings' "$config"
echo 'Labwc portal tests passed'
