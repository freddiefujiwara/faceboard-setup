#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd)"
mode="${1:---dry-run}"
[[ "$mode" == --dry-run || "$mode" == --apply || "$mode" == --upgrade-reviewed ]] || exit 2
echo 'Install the optional local capability helper. Keep existing browser and voice services unchanged.'
[[ "$mode" == --apply || "$mode" == --upgrade-reviewed ]] || exit 0
[[ $(id -u) != 0 ]] || exit 2
dest="$HOME/.local/bin/faceboard-capability"
[[ ! -L "$HOME/.local" && ! -L "$(dirname "$dest")" && ! -L "$dest" ]] || exit 2
if [[ -e "$dest" ]]; then
  if ! cmp -s "$root/faceboard-capability" "$dest"; then
    [[ "$mode" == --upgrade-reviewed && -f "$dest" && -O "$dest" && "$(sha256sum "$dest" | cut -d' ' -f1)" == ecbbacef63b68e43c5b5c5fba0acfc9710a528076a0011122c87f58bfc05e73b ]] || { echo 'Existing helper unchanged.' >&2; exit 2; }
    backups="$HOME/.local/share/faceboard-capability-backup"
    [[ ! -L "$HOME/.local/share" && ! -L "$backups" ]] || exit 2
    mkdir -p -m 0700 "$backups"
    [[ -d "$backups" && -O "$backups" && "$(stat -c %a "$backups")" == 700 ]] || exit 2
    backup=$(mktemp -d "$backups/previous-XXXXXXXX")
    install -m 0600 "$dest" "$backup/faceboard-capability"
    cmp -s "$dest" "$backup/faceboard-capability"
    stage=$(mktemp "$HOME/.local/bin/.capability-stage-XXXXXXXX")
    trap 'rm -f "$stage"' EXIT
    install -m 0755 "$root/faceboard-capability" "$stage"
    cmp -s "$root/faceboard-capability" "$stage"
    mv -f "$stage" "$dest"
  fi
else
  install -D -m 0755 "$root/faceboard-capability" "$dest"
fi
