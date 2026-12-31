#!/usr/bin/env bash
# Standalone entry point for a fresh Ubuntu user. No Node or npm required.
set -euo pipefail
setup_version=0.1.12
mise_version=2026.12.21
node_version=24.24.0
python_version=3.14.11
mode="${1:---dry-run}"
local_source=''
core_only=0
usage() { echo 'Usage: install.sh [--dry-run|--apply] [--core-only] [--local]' >&2; exit 2; }
[[ "$mode" == --apply || "$mode" == --dry-run ]] || usage
if (( $# )); then shift; fi
for flag in "$@"; do
  case "$flag" in
    --local) [[ -z "$local_source" ]] || usage; local_source=--local ;;
    --core-only) [[ "$core_only" == 0 ]] || usage; core_only=1 ;;
    *) usage ;;
  esac
done
echo "Faceboard Setup $setup_version"
echo "mise $mise_version / Node.js $node_version / Python $python_version"
echo 'Install missing prerequisites, user runtime, and Faceboard service.'
[[ "$core_only" == 1 ]] || echo 'Desktop: Labwc, Waybar, foot and Chromium (Snap).'
echo 'Existing Faceboard installations are not changed.'
[[ "$mode" == --apply ]] || exit 0

fail() { echo "$*" >&2; exit 2; }
[[ $(id -u) != 0 ]] || fail 'Run as the desktop user, not root.'
[[ "$(uname -s)" == Linux && -r /etc/os-release ]] || fail 'Ubuntu is required.'
grep -qx 'ID=ubuntu' /etc/os-release || fail 'Ubuntu is required.'
[[ "$HOME" == /* && -d "$HOME" ]] || fail 'An absolute home directory is required.'
[[ "${XDG_CONFIG_HOME:-$HOME/.config}" == "$HOME/.config" ]] || fail 'Use the default XDG config directory.'
for path in "$HOME/.local" "$HOME/.local/bin" "$HOME/.local/share" "$HOME/.config" "$HOME/.config/systemd" "$HOME/.config/systemd/user" "$HOME/.config/systemd/user/default.target.wants"; do
  [[ ! -L "$path" ]] || fail "Refusing a symlink: $path"
done
for path in "$HOME/.local/share/faceboard-app" "$HOME/.config/systemd/user/faceboard.service" "$HOME/.config/systemd/user/faceboard.service.d" "$HOME/.config/systemd/user/default.target.wants/faceboard.service"; do
  [[ ! -e "$path" && ! -L "$path" ]] || fail "Existing setup is unchanged: $path"
done
command -v systemctl >/dev/null || fail 'A user systemd session is required.'
load=$(systemctl --user show faceboard.service -p LoadState --value 2>/dev/null || true)
[[ "$load" == not-found ]] || fail 'A working user systemd session without Faceboard is required.'
case $(uname -m) in
  x86_64) platform=linux-x64; digest=43f7f3f2176f0cbf5ff69345604c86d55d6dacf062a73c5a4805b952afe406c0 ;;
  aarch64|arm64) platform=linux-arm64; digest=fefd730df3d53ff0049cc8d376c7e06fe982cce05db4dbbfd617494c2d805f18 ;;
  *) fail 'This installer supports Linux x64 and arm64.' ;;
esac
if [[ -n "$local_source" ]]; then
  source_root="$(cd -- "$(dirname -- "$0")" && pwd)"
  [[ -f "$source_root/package.json" && -f "$source_root/bin/faceboard-setup.mjs" ]] || fail 'Run --local from the setup source tree.'
fi

# Only missing base prerequisites can require administrator authentication.
# Never upgrade the OS or alter connections/desktop sessions from here.
missing=()
for entry in curl:curl python3:python3 xz:xz-utils; do
  cmd=${entry%%:*}; pkg=${entry#*:}
  command -v "$cmd" >/dev/null || missing+=("$pkg")
done
[[ -s /etc/ssl/certs/ca-certificates.crt ]] || missing+=(ca-certificates)
if (( ${#missing[@]} )); then
  command -v sudo >/dev/null && command -v apt-get >/dev/null || fail 'sudo and apt-get are required to install missing prerequisites.'
  printf 'Missing Ubuntu packages: %s\n' "${missing[*]}"
  sudo apt-get update
  sudo apt-get install --no-install-recommends -y "${missing[@]}"
fi
for cmd in curl python3 xz sha256sum install mktemp; do
  command -v "$cmd" >/dev/null || fail "Required command is missing: $cmd"
done
python3 - <<'PORT' || exit 2
import socket
with socket.socket() as s:
    try: s.bind(("127.0.0.1", 2525))
    except OSError: raise SystemExit("Port 2525 is already in use.")
PORT
if [[ -n "$local_source" ]]; then
  python3 -c 'import json,sys; p=json.load(open(sys.argv[1])); assert p["name"]=="faceboard-setup" and p["version"]==sys.argv[2]' "$source_root/package.json" "$setup_version" || fail 'Local Setup version does not match.'
else
  # Fail before downloading runtimes until this exact Setup release exists.
  metadata=$(curl -fsSL --proto '=https' --max-time 20 "https://registry.npmjs.org/faceboard-setup/$setup_version") || fail 'Setup release is not available yet.'
  printf '%s' "$metadata" | python3 -c 'import json,sys; p=json.load(sys.stdin); assert p["name"]=="faceboard-setup" and p["version"]==sys.argv[1]' "$setup_version" || fail 'Setup release is not available yet.'
fi

mise="$HOME/.local/bin/mise"
if [[ -e "$mise" || -L "$mise" ]]; then
  [[ -x "$mise" && -f "$mise" ]] || fail 'Review the existing mise installation.'
  echo 'Using existing mise.'
else
  if command -v mise >/dev/null; then fail 'Another mise installation exists. Review it before installing.'; fi
  mkdir -p "$HOME/.local/bin"
  umask 077
  tmp=$(mktemp -d "$HOME/.local/bin/.faceboard-install-XXXXXXXX")
  trap 'rm -rf -- "$tmp"' EXIT
  asset="mise-v$mise_version-$platform"
  curl -fsSL --proto '=https' --max-time 180 -o "$tmp/mise" "https://github.com/jdx/mise/releases/download/v$mise_version/$asset"
  printf '%s  %s\n' "$digest" "$tmp/mise" | sha256sum -c --status || fail 'mise checksum failed.'
  chmod 755 "$tmp/mise"
  mv -T -n "$tmp/mise" "$mise"
  [[ ! -e "$tmp/mise" ]] || fail 'Another mise installation appeared; it was not changed.'
  "$mise" --version
fi
# Explicit versions; do not edit existing shell startup or global mise defaults.
cd -- "$HOME"
"$mise" install "node@$node_version" "python@$python_version"
"$mise" exec "node@$node_version" -- node -e 'if(process.versions.node!==process.argv[1])process.exit(1)' "$node_version"
"$mise" exec "python@$python_version" -- python -c 'import sys,ssl; assert ".".join(map(str,sys.version_info[:3]))==sys.argv[1]' "$python_version"
if [[ -n "$local_source" ]]; then
  "$mise" exec "node@$node_version" -- node "$source_root/bin/faceboard-setup.mjs" bootstrap --apply
else
  "$mise" exec "node@$node_version" -- npm exec --yes --ignore-scripts --package "faceboard-setup@$setup_version" -- faceboard-setup bootstrap --apply
fi
if [[ "$core_only" == 0 ]]; then
  "$mise" exec "node@$node_version" -- "$HOME/.local/share/faceboard-app/app/node_modules/.bin/faceboard-setup" desktop --apply ||
    fail 'Core is installed. Retry with faceboard-setup desktop --apply from the installed package.'
fi
