#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd)"
mode="${1:---dry-run}"
[[ "$mode" == --dry-run || "$mode" == --apply || "$mode" == --upgrade-reviewed ]] || exit 2
echo 'Install the reviewed Surface Chromium controller without restarting a service.'
[[ "$mode" != --dry-run ]] || exit 0
[[ $(id -u) != 0 ]] || exit 2
dest="$HOME/.local/bin/faceboard-chromium.mjs"
[[ ! -L "$HOME/.local" && ! -L "$(dirname "$dest")" && ! -L "$dest" ]] || exit 2
modules=("$HOME/.local/bin/target-close.mjs" "$HOME/.local/bin/public-text.mjs" "$HOME/.local/bin/capability-server.mjs" "$HOME/.local/bin/manual-public.mjs" "$HOME/.local/bin/tab-catalog.mjs" "$HOME/.local/bin/manual-targets.mjs")
for module in "${modules[@]}"; do
  [[ ! -L "$module" ]] || exit 2
  if [[ -e "$module" ]]; then
    cmp -s "$root/$(basename "$module")" "$module" || [[ "$mode" == --upgrade-reviewed && "$(basename "$module")" == tab-catalog.mjs && -f "$module" && -O "$module" && "$(sha256sum "$module"|cut -d' ' -f1)" == c39247c7520b2d37037bfdf17556e958ec86abfbd4a469bcedc5c0dc14b76d58 ]] || [[ "$mode" == --upgrade-reviewed && "$(basename "$module")" == capability-server.mjs && -f "$module" && -O "$module" && "$(sha256sum "$module"|cut -d' ' -f1)" == 57890ea76632d5da5db91ed58764f8029a1752eb32a5d260a17d1519be244db2 ]] || [[ "$mode" == --upgrade-reviewed && "$(basename "$module")" == manual-public.mjs && -f "$module" && -O "$module" && -f "$dest" && -O "$dest" && "$(sha256sum "$dest"|cut -d' ' -f1)" == 55edbf17e6b6f92ebf338acf42c8afe40db3076b0fa1ca29459f2b1f8f2c7ebd && "$(sha256sum "$module"|cut -d' ' -f1)" == 663a48b8f42bcfa1ec960a7f38e0d9c3cff208c2be16eec74e2c64c7a043bcac ]] || { echo 'Existing module unchanged; review differences first.' >&2; exit 2; }
  fi
done
if [[ -e "$dest" ]] && ! cmp -s "$root/faceboard-chromium.mjs" "$dest"; then
  [[ "$mode" == --upgrade-reviewed ]] || { echo 'Existing controller unchanged; review differences first.' >&2; exit 2; }
  [[ -f "$dest" && -O "$dest" ]] || exit 2
  hash=$(sha256sum "$dest" | cut -d' ' -f1)
  case "$hash" in
    4830ea48317a15b1d00b8a480b16d72b2424cd994bfbde84b77cc69418b22f47|bf5f7b1efd37b5af9297713e3b5a9c84ba47f4f836b3071575fc1ca576fd94a4|5f1ce796d647b66d14549892f9695ece03f53189160b5483b49a6a3e09948c56|55edbf17e6b6f92ebf338acf42c8afe40db3076b0fa1ca29459f2b1f8f2c7ebd|0800d69718eb68a30de3b190108a4101b7a6aa8bb361b8e4a8c65ce561bb5566|3188a47de883976ab68efba47a8bc3921c8bf60e6ffa948671922947552c2d40|0f6484721dbcb7edb892fa6357c778265961448bbb22378b27bc455f4e4d345e|df6c897b110073163cdab49aeeaf09ce027fa33b095f5ec8d2a1d3bba4c61384) ;;
    *) echo 'Unreviewed controller unchanged.' >&2; exit 2;;
  esac
  backups="$HOME/.local/share/faceboard-controller-backup"
  [[ ! -L "$HOME/.local/share" && ! -L "$backups" ]] || exit 2
  mkdir -p -m 0700 "$backups"
  [[ -d "$backups" && -O "$backups" && "$(stat -c %a "$backups")" == 700 ]] || exit 2
  backup=$(mktemp -d "$backups/previous-XXXXXXXX")
  install -m 0600 "$dest" "$backup/faceboard-chromium.mjs"
  cmp -s "$dest" "$backup/faceboard-chromium.mjs"
  if [[ -f "$HOME/.local/bin/manual-public.mjs" ]]; then install -m 0600 "$HOME/.local/bin/manual-public.mjs" "$backup/manual-public.mjs"; fi
  if [[ -f "$HOME/.local/bin/capability-server.mjs" ]]; then install -m 0600 "$HOME/.local/bin/capability-server.mjs" "$backup/capability-server.mjs"; fi
  if [[ -f "$HOME/.local/bin/tab-catalog.mjs" ]]; then install -m 0600 "$HOME/.local/bin/tab-catalog.mjs" "$backup/tab-catalog.mjs"; fi
  echo "Controller backup: $backup/faceboard-chromium.mjs"
fi
mkdir -p "$(dirname "$dest")"
stage=$(mktemp -d "$(dirname "$dest")/.controller-stage-XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
for module in "${modules[@]}"; do
  file=$(basename "$module")
  install -m 0644 "$root/$file" "$stage/$file"
  cmp -s "$root/$file" "$stage/$file"
done
install -m 0644 "$root/faceboard-chromium.mjs" "$stage/faceboard-chromium.mjs"
cmp -s "$root/faceboard-chromium.mjs" "$stage/faceboard-chromium.mjs"
# The old process remains running. Install dependencies before atomically
# swapping the controller entry point, so failure cannot leave a broken import.
for module in "${modules[@]}"; do
  if [[ -e "$module" ]] && ! cmp -s "$stage/$(basename "$module")" "$module"; then mv -f "$stage/$(basename "$module")" "$module"; else [[ -e "$module" ]] || mv -f "$stage/$(basename "$module")" "$module"; fi
done
if [[ ! -e "$dest" ]] || ! cmp -s "$root/faceboard-chromium.mjs" "$dest"; then
  mv -f "$stage/faceboard-chromium.mjs" "$dest"
fi
