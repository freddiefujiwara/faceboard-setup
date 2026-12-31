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
modules=("$HOME/.local/bin/target-close.mjs" "$HOME/.local/bin/public-text.mjs" "$HOME/.local/bin/capability-server.mjs")
for file in "$dest" "${modules[@]}"; do
  [[ ! -L "$file" ]] || exit 2
  if [[ -e "$file" ]]; then
    cmp -s "$root/$(basename "$file")" "$file" || { echo 'Existing controller unchanged; review the differences first.' >&2; exit 2; }
  fi
done
for module in "${modules[@]}"; do
  [[ -e "$module" ]] || install -D -m 0644 "$root/$(basename "$module")" "$module"
done
[[ -e "$dest" ]] || install -D -m 0644 "$root/faceboard-chromium.mjs" "$dest" 
