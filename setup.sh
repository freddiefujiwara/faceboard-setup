#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd)"
profile="${1:-}"
mode="${2:---dry-run}"
case "$profile" in
  surface-go2) ;;
  thinkpad) echo 'ThinkPad profile is not verified.' >&2; exit 2 ;;
  *) echo 'Usage: ./setup.sh surface-go2 [--dry-run|--apply]' >&2; exit 2 ;;
esac
case "$mode" in --dry-run|--apply) ;; *) exit 2 ;; esac
if [[ "$mode" == "--apply" && $(id -u) == 0 ]]; then
  echo 'Run as the desktop user, not root.' >&2
  exit 2
fi
backup=""
for source in "$root/common/home" "$root/devices/$profile/home"; do
  while IFS= read -r -d '' file; do
    rel="${file#"$source/"}"
    dest="$HOME/$rel"
    echo "$mode: $rel"
    [[ "$mode" == "--apply" ]] || continue
    if [[ -L "$dest" || -L "$(dirname -- "$dest")" ]]; then
      echo "Refusing a symlink: $rel" >&2; exit 2
    fi
    if [[ -f "$dest" ]] && cmp -s "$file" "$dest"; then continue; fi
    if [[ -e "$dest" ]]; then
      [[ -f "$dest" ]] || { echo "Not a file: $rel" >&2; exit 2; }
      if [[ -z "$backup" ]]; then
        backup="$(mktemp -d "$HOME/.faceboard-setup-backup-XXXXXXXX")"
        chmod 700 "$backup"
      fi
      install -D -m "$(stat -c %a "$dest")" "$dest" "$backup/$rel"
    fi
    install -D -m "$(stat -c %a "$file")" "$file" "$dest"
  done < <(find "$source" -type f -print0 | sort -z)
done
if [[ -n "$backup" ]]; then echo "Backup: $backup"; fi
echo 'No services restarted. Review before enabling.'
