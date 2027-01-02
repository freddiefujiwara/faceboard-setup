#!/usr/bin/env bash
# Install only the common user-space Faceboard server and settings.
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")/.." && pwd)"
mode="${1:---dry-run}"
[[ "$mode" == --dry-run || "$mode" == --apply ]] || exit 2
# Read only the fixed version keys; never source an executable file.
version() { sed -n "s/^$1=//p" "$root/common/versions.env"; }
node_version=$(version NODE_VERSION)
faceboard_version=$(version FACEBOARD_VERSION)
ui_version=$(version FACEBOARD_UI_VERSION)
board_version=$(version BOARD_JSON_VERSION)
[[ "$node_version" =~ ^24\.[0-9]+\.[0-9]+$ && "$faceboard_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && "$ui_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && "$board_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 2

echo "Faceboard $faceboard_version / Node.js $node_version"
echo 'Install: user npm package, local settings, Faceboard user service'
echo 'Start: http://127.0.0.1:2525/'
echo 'No OS packages, browser settings, AI pairing, or existing configuration changed.'
[[ "$mode" == --apply ]] || exit 0
fail() { echo "$*" >&2; exit 2; }
[[ $(id -u) != 0 ]] || fail 'Run as the desktop user, not root.'
[[ "$HOME" == /* && -d "$HOME" ]] || fail 'An absolute home directory is required.'
[[ "${XDG_CONFIG_HOME:-$HOME/.config}" == "$HOME/.config" ]] || fail 'Use the default XDG config directory for this installer.'
mise="$HOME/.local/bin/mise"
[[ -x "$mise" ]] || fail 'Install mise at ~/.local/bin/mise first.'
command -v python3 >/dev/null && command -v curl >/dev/null && command -v systemctl >/dev/null || fail 'python3, curl and systemd are required.'
share="$HOME/.local/share"
target="$share/faceboard-app"
units="$HOME/.config/systemd/user"
unit="$units/faceboard.service"
for dir in "$HOME/.local" "$share" "$HOME/.config" "$HOME/.config/systemd" "$units"; do
  [[ ! -L "$dir" ]] || fail "Refusing a symlink: $dir"
done
wants="$units/default.target.wants/faceboard.service"
for file in "$target" "$unit" "$unit.d" "$wants"; do
  [[ ! -e "$file" && ! -L "$file" ]] || fail "Existing setup is unchanged: $file"
done
load=$(systemctl --user show faceboard.service -p LoadState --value 2>/dev/null || true)
[[ "$load" == not-found ]] || fail 'A working user systemd session without Faceboard is required.'
# Refuse a port already used by another process.
python3 - <<'PY' || exit 2
import socket
with socket.socket() as s:
    try: s.bind(('127.0.0.1', 2525))
    except OSError: raise SystemExit('Port 2525 is already in use.')
PY
umask 077
mkdir -p "$share" "$units"
lock="$share/.faceboard-bootstrap.lock"
mkdir "$lock" 2>/dev/null || fail 'Another bootstrap is in progress.'
stage=''
installed=0
unit_created=0
success=0
cleanup() {
  code=$?
  if [[ "$success" == 0 && "$unit_created" == 1 ]]; then
    # Stop only the unit this installer created. Keep the new app for diagnosis
    # if the service cannot be stopped; never remove existing user files.
    if systemctl --user disable --now faceboard.service >/dev/null 2>&1; then
      rm -f -- "$unit"
      systemctl --user daemon-reload >/dev/null 2>&1 || true
    fi
  fi
  [[ -z "$stage" ]] || rm -rf -- "$stage"
  rmdir "$lock" || true
  if [[ "$success" == 0 && "$installed" == 1 ]]; then
    echo "Install did not finish. New files kept for review: $target" >&2
  fi
  exit "$code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
# Recheck after taking the lock.
[[ ! -e "$target" && ! -L "$target" && ! -e "$unit" && ! -L "$unit" && ! -e "$unit.d" && ! -L "$unit.d" && ! -e "$wants" && ! -L "$wants" ]] || fail 'Existing setup is unchanged.'
stage=$(mktemp -d "$share/.faceboard-stage-XXXXXXXX")
mkdir -p "$stage/app"
# Pack this exact Setup source into the managed npm directory, not an npx
# cache reference. Subsequent explicit npm upgrades can replace it.
packed=$("$mise" exec "node@$node_version" -- npm pack --json --ignore-scripts --pack-destination "$stage/app" "$root") || fail 'Could not pack Setup.'
setup_archive=$(printf '%s' "$packed" | python3 -c 'import json,sys,re; p=json.load(sys.stdin)[0]; f=p["filename"]; assert p["name"]=="faceboard-setup" and re.fullmatch(r"faceboard-setup-[0-9]+\.[0-9]+\.[0-9]+\.tgz",f); print(f)')
"$mise" exec "node@$node_version" -- npm install --prefix "$stage/app" --save-exact --omit=dev --ignore-scripts --no-audit --no-fund \
  "faceboard@$faceboard_version" "faceboard-ui@$ui_version" "board-json@$board_version" "$stage/app/$setup_archive"
"$mise" exec "node@$node_version" -- node -e 'const root=process.argv[1];for(const pair of process.argv.slice(2)){const [name,v]=pair.split("@");const p=require(root+"/node_modules/"+name+"/package.json");if(p.name!==name||p.version!==v)process.exit(1)}' "$stage/app" "faceboard@$faceboard_version" "faceboard-ui@$ui_version" "board-json@$board_version"
test -x "$stage/app/node_modules/faceboard-setup/common/pending/settings/faceboard-settings"
test -f "$stage/app/node_modules/faceboard-setup/common/pending/settings/update_inventory.py"
mv -T -n -- "$stage" "$target"
[[ ! -e "$stage" ]] || fail 'Existing setup is unchanged.'
stage=''
installed=1
# Use systemd specifiers instead of embedding a private home path.
(
  set -o noclobber
  cat > "$unit" <<UNIT
[Unit]
Description=Faceboard display
[Service]
WorkingDirectory=%h/.local/share/faceboard-app/app
ExecStart=%h/.local/bin/mise exec node@$node_version -- %h/.local/share/faceboard-app/app/node_modules/.bin/faceboard serve --port 2525 --settings-command %h/.local/share/faceboard-app/app/node_modules/faceboard-setup/common/pending/settings/faceboard-settings --browser-profile-dir %h/snap/chromium/common/faceboard-kiosk --browser-profile-dir %h/snap/chromium/common/faceboard-manual
Restart=on-failure
[Install]
WantedBy=default.target
UNIT
)
unit_created=1
systemctl --user daemon-reload
systemctl --user enable --now faceboard.service
for i in {1..20}; do
  if curl -fsS --max-time 2 http://127.0.0.1:2525/health 2>/dev/null | python3 -c 'import json,sys; assert json.load(sys.stdin).get("ok") is True' 2>/dev/null &&
     systemctl --user is-active --quiet faceboard.service &&
     curl -fsS --max-time 8 -H "X-Faceboard: 1" -H "Content-Type: application/json" -d '{"action":"status"}' http://127.0.0.1:2525/settings 2>/dev/null | python3 -c 'import json,sys; x=json.load(sys.stdin); assert x["ok"] and x["capabilities"]["updates"]' 2>/dev/null; then
    success=1
    break
  fi
  sleep 1
done
[[ "$success" == 1 ]] || fail 'Faceboard did not become ready.'
echo 'Ready: http://127.0.0.1:2525/'
