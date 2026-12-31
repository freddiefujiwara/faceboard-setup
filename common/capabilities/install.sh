#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd)"
mode="${1:---dry-run}"
[[ "$mode" == --dry-run || "$mode" == --apply ]] || exit 2
echo 'Install the optional local capability helper. Keep existing browser and voice services unchanged.'
[[ "$mode" == --apply ]] || exit 0
[[ $(id -u) != 0 ]] || exit 2
dest="$HOME/.local/bin/faceboard-capability"
[[ ! -L "$HOME/.local" && ! -L "$(dirname "$dest")" && ! -L "$dest" ]] || exit 2
if [[ -e "$dest" ]]; then
  cmp -s "$root/faceboard-capability" "$dest" || { echo 'Existing helper unchanged.' >&2; exit 2; }
else
  install -D -m 0755 "$root/faceboard-capability" "$dest"
fi
