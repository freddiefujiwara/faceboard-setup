#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd)"
mode="${1:---dry-run}"
[[ "$mode" == --dry-run || "$mode" == --apply ]] || exit 2
echo 'Install the optional Gemini voice service. Keep Muse active.'
[[ "$mode" == --apply ]] || exit 0
fail(){ echo "$*" >&2; exit 2; }
[[ $(id -u) != 0 ]] || fail 'Run as the desktop user.'
[[ "${XDG_CONFIG_HOME:-$HOME/.config}" == "$HOME/.config" ]] || fail 'Use the default XDG config directory.'
[[ -f "$HOME/.local/share/faceboard-voice/node_modules/faceboard-gemini/bin/faceboard-gemini.js" ]] || fail 'Install faceboard-gemini in ~/.local/share/faceboard-voice first.'
[[ -x "$HOME/.local/bin/mise" ]] || fail 'mise is required.'
command -v parec >/dev/null && command -v pacat >/dev/null || fail 'Install pulseaudio-utils first.'
[[ "$(systemctl --user show faceboard-muse.service -p LoadState --value)" == loaded ]] || fail 'Review the existing Muse service first.'
dest="$HOME/.config/systemd/user/faceboard-gemini.service"
[[ ! -L "$dest" && ! -L "$(dirname "$dest")" ]] || fail 'Refusing a symlink.'
if [[ -e "$dest" ]]; then
  cmp -s "$root/faceboard-gemini.service" "$dest" || fail 'Existing voice service is unchanged.'
else
  install -D -m 0600 "$root/faceboard-gemini.service" "$dest"
fi
systemctl --user daemon-reload
echo 'Voice service installed, not started. Select Gemini Live in Faceboard settings.'
