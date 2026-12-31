#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd)"
mode="${1:---dry-run}"
[[ "$mode" == --dry-run || "$mode" == --apply ]] || exit 2
echo 'Install the reviewed Surface Chromium controller without restarting a service.'
[[ "$mode" == --apply ]] || exit 0
[[ $(id -u) != 0 ]] || exit 2
dest="$HOME/.local/bin/faceboard-chromium.mjs"
[[ ! -L "$HOME/.local" && ! -L "$(dirname "$dest")" && ! -L "$dest" ]] || exit 2
module="$HOME/.local/bin/target-close.mjs"
[[ ! -L "$module" ]] || exit 2
for file in "$dest" "$module"; do
  if [[ -e "$file" ]]; then
    cmp -s "$root/$(basename "$file")" "$file" || { echo 'Existing controller unchanged; review the differences first.' >&2; exit 2; }
  fi
done
[[ -e "$module" ]] || install -D -m 0644 "$root/target-close.mjs" "$module"
[[ -e "$dest" ]] || install -D -m 0644 "$root/faceboard-chromium.mjs" "$dest" 
