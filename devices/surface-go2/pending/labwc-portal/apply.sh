#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
desktop_ok() { [[ ${XDG_CURRENT_DESKTOP:-} == labwc || ${XDG_CURRENT_DESKTOP:-} == labwc:wlroots ]]; }
portal_dir() { echo /usr/share/xdg-desktop-portal/portals; }
exists() { [[ -e "$1" || -L "$1" ]]; }
installed_matches() {
  [[ -d "$backends" && ! -L "$backends" &&
     -f "$config" && ! -L "$config" &&
     -f "$dropin" && ! -L "$dropin" &&
     -f "$marker" && ! -L "$marker" ]] &&
  cmp -s "$config" "$root/labwc-portals.conf" &&
  cmp -s "$dropin" "$root/90-faceboard-labwc.conf" &&
  [[ $(cat "$marker") == faceboard-labwc-portal-v1 &&
     $(readlink "$backends/gtk.portal") == "$portals/gtk.portal" &&
     $(readlink "$backends/gnome-keyring.portal") == "$portals/gnome-keyring.portal" &&
     $(find "$backends" -mindepth 1 -maxdepth 1 | wc -l) == 3 ]]
}
main() {
  local mode="${1:---dry-run}" portals config dropin backends marker
  case "$mode" in --dry-run|--apply|--rollback) ;; *) echo "Unknown mode" >&2; return 2;; esac
  if [[ "$mode" != --rollback ]]; then
    desktop_ok || { echo 'This profile is only for Labwc (not GNOME).' >&2; return 2; }
  fi
  [[ $(id -u) != 0 ]] || { echo 'Run as the desktop user.' >&2; return 2; }
  [[ ${XDG_CONFIG_HOME:-$HOME/.config} == "$HOME/.config" ]] ||
    { echo 'Non-default XDG_CONFIG_HOME is not supported.' >&2; return 2; }
  portals=$(portal_dir)
  config="$HOME/.config/xdg-desktop-portal/labwc-portals.conf"
  dropin="$HOME/.config/systemd/user/xdg-desktop-portal.service.d/90-faceboard-labwc.conf"
  backends="$HOME/.config/faceboard/portal-backends"
  marker="$backends/.faceboard-owned"
  for dir in "$HOME/.config" "$HOME/.config/xdg-desktop-portal" "$HOME/.config/systemd" \
    "$HOME/.config/systemd/user" "$(dirname "$dropin")" "$HOME/.config/faceboard"; do
    [[ ! -L "$dir" ]] || { echo "Refusing symlink: $dir" >&2; return 2; }
  done
  if [[ "$mode" == --rollback ]]; then
    installed_matches || { echo 'Not an unchanged managed installation; review manually.' >&2; return 2; }
    rm -- "$config" "$dropin" "$backends/gtk.portal" "$backends/gnome-keyring.portal" "$marker"
    rmdir "$backends"
    echo 'Rollback complete. Restart the user portal manually.'
    return 0
  fi
  for file in gtk.portal gnome-keyring.portal; do
    [[ -f "$portals/$file" ]] || { echo "Missing portal: $file" >&2; return 2; }
  done
  if installed_matches; then echo 'Already installed.'; return 0; fi
  for path in "$config" "$dropin" "$backends"; do
    if exists "$path"; then echo "Existing configuration: $path. Review before changing." >&2; return 2; fi
  done
  echo "$mode: configure GTK and keep GNOME Keyring portal in a dedicated backend directory."
  [[ "$mode" == --apply ]] || return 0
  mkdir -p -- "$(dirname "$config")" "$(dirname "$dropin")" "$(dirname "$backends")"
  mkdir -- "$backends"
  ln -s -- "$portals/gtk.portal" "$backends/gtk.portal"
  ln -s -- "$portals/gnome-keyring.portal" "$backends/gnome-keyring.portal"
  install -m 644 -- "$root/labwc-portals.conf" "$config"
  install -m 644 -- "$root/90-faceboard-labwc.conf" "$dropin"
  printf '%s\n' faceboard-labwc-portal-v1 > "$marker"
  echo 'Installed. Restart the user portal manually.'
}
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi
