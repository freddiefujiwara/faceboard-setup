#!/usr/bin/env bash
# Exercise the actual standalone installer on an Ubuntu CI runner.
# Mise and both runtimes are downloaded for real. systemd alone is simulated.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "$(id -u)" != 0 ]] || { echo 'Use a non-root test runner.'; exit 2; }
root=$PWD
tmp=$(mktemp -d)
export HOME="$tmp/home" XDG_CONFIG_HOME="$tmp/home/.config" XDG_STATE_HOME="$tmp/state"
export XDG_DATA_HOME="$tmp/home/.local/share" XDG_CACHE_HOME="$tmp/cache"
export MISE_DATA_DIR="$tmp/home/.local/share/mise" MISE_CACHE_DIR="$tmp/cache/mise"
export MISE_CONFIG_DIR="$tmp/home/.config/mise"
export npm_config_cache="$tmp/npm-cache"
export BOOTSTRAP_TEST_DIR="$tmp"
mkdir -p "$HOME" "$tmp/bin"
cleanup() {
  if [[ -f "$tmp/pid" ]]; then kill "$(cat "$tmp/pid")" 2>/dev/null || true; fi
  rm -rf "$tmp"
}
trap cleanup EXIT

# Avoid a preinstalled CI mise on PATH, while preserving the Ubuntu tools.
export PATH="$tmp/bin:/usr/bin:/bin"
cat > "$tmp/bin/systemctl" <<'SH'
#!/bin/bash
set -eu
[[ "$1" == --user ]]
shift
case "$1" in
  show) echo not-found ;;
  daemon-reload) ;;
  enable)
    [[ "$*" == 'enable --now faceboard.service' ]]
    app="$HOME/.local/share/faceboard-app/app"
    "$HOME/.local/bin/mise" exec node@24.24.0 -- "$app/node_modules/.bin/faceboard" serve --port 2525 --settings-command "$app/node_modules/faceboard-setup/common/pending/settings/faceboard-settings" > "$BOOTSTRAP_TEST_DIR/server.log" 2>&1 &
    echo "$!" > "$BOOTSTRAP_TEST_DIR/pid"
    ;;
  is-active) [[ -f "$BOOTSTRAP_TEST_DIR/pid" ]] && kill -0 "$(cat "$BOOTSTRAP_TEST_DIR/pid")" ;;
  disable) [[ "$*" == 'disable --now faceboard.service' ]]; kill "$(cat "$BOOTSTRAP_TEST_DIR/pid")" 2>/dev/null || true ;;
  *) exit 2 ;;
esac
SH
cat > "$tmp/bin/sudo" <<'SH'
#!/bin/bash
echo 'Unexpected admin package install during CI' >&2
exit 2
SH
chmod +x "$tmp/bin/systemctl" "$tmp/bin/sudo"
bash install.sh --dry-run | grep -q 'Faceboard Setup 0.1.11'
[[ -z "$(ls -A "$HOME")" ]]
if bash install.sh --unknown; then exit 1; fi
mkdir -p "$HOME/.config/systemd/user"
printf 'existing user service\n' > "$HOME/.config/systemd/user/faceboard.service"
if bash install.sh --apply --local --core-only; then exit 1; fi
grep -qx 'existing user service' "$HOME/.config/systemd/user/faceboard.service"
[[ ! -e "$HOME/.local" ]]
rm "$HOME/.config/systemd/user/faceboard.service"

# Missing release and bad checksum refuse before installing a binary.
cat > "$tmp/bin/curl" <<'SH'
#!/bin/bash
set -eu
for arg in "$@"; do
  case "$arg" in
    https://registry.npmjs.org/faceboard-setup/*) exit 22 ;;
    https://github.com/jdx/mise/releases/download/*)
      while [[ $# -gt 1 ]]; do
        if [[ "$1" == -o ]]; then printf bad-data > "$2"; exit 0; fi
        shift
      done
      exit 2 ;;
  esac
done
exec /usr/bin/curl "$@"
SH
chmod +x "$tmp/bin/curl"
if bash install.sh --apply; then exit 1; fi
[[ ! -e "$HOME/.local/bin/mise" ]]
if bash install.sh --apply --local --core-only; then exit 1; fi
[[ ! -e "$HOME/.local/bin/mise" ]]
rm "$tmp/bin/curl"

# No network-free test double for mise: this uses the checksum-verified
# official binary, installs exact runtimes and launches the actual npm CLI.
bash install.sh --apply --local --core-only
"$HOME/.local/bin/mise" --version | grep -F '2026.12.21'
"$HOME/.local/bin/mise" exec node@24.24.0 -- node --version | grep -Fx v24.24.0
"$HOME/.local/bin/mise" exec python@3.14.11 -- python --version | grep -Fx 'Python 3.14.11'
curl -fsS http://127.0.0.1:2525/health | python3 -c 'import json,sys; assert json.load(sys.stdin)=={"ok":True}'
curl -fsS -H 'X-Faceboard: 1' -H 'Content-Type: application/json' -d '{"action":"status"}' http://127.0.0.1:2525/settings | python3 -c 'import json,sys; x=json.load(sys.stdin); assert x["ok"] and x["capabilities"]["updates"]'
# Repeat must refuse the existing service, not reinstall tools.
if bash install.sh --apply --local --core-only; then exit 1; fi
echo 'Standalone real runtime and Faceboard install passed.'
