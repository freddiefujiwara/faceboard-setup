#!/usr/bin/env bash
# Real registry install and Faceboard HTTP endpoint; systemd/mise are
# simulated so the host desktop and services are never touched.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
export HOME="$tmp/home" XDG_CONFIG_HOME="$tmp/home/.config" XDG_STATE_HOME="$tmp/state"
export npm_config_cache="$tmp/cache"
mkdir -p "$HOME/.local/bin" "$tmp/bin"
export PATH="$tmp/bin:$PATH"
export BOOTSTRAP_TEST_DIR="$tmp"
cleanup() {
  if [[ -f "$tmp/pid" ]]; then kill "$(cat "$tmp/pid")" 2>/dev/null || true; fi
  rm -rf "$tmp"
}
trap cleanup EXIT
cat > "$HOME/.local/bin/mise" <<'SH'
#!/bin/bash
set -eu
[[ "$1" == exec && "$2" == node@24.24.0 && "$3" == -- ]]
shift 3
if [[ "${BOOTSTRAP_FAIL_NPM:-0}" == 1 && "$1" == npm ]]; then exit 9; fi
exec "$@"
SH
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
    app="$HOME/.local/share/faceboard-app"
    # Start the actual installed CLI using the settings helper from the unit.
    grep -Fq "ExecStart=%h/.local/bin/mise exec node@24.24.0 -- %h/.local/share/faceboard-app/app/node_modules/.bin/faceboard serve --port 2525 --settings-command %h/.local/share/faceboard-app/app/node_modules/faceboard-setup/common/pending/settings/faceboard-settings --browser-profile-dir %h/snap/chromium/common/faceboard-kiosk --browser-profile-dir %h/snap/chromium/common/faceboard-manual" "$HOME/.config/systemd/user/faceboard.service"
    "$app/app/node_modules/.bin/faceboard" serve --port 2525 --settings-command "$app/app/node_modules/faceboard-setup/common/pending/settings/faceboard-settings" > "$BOOTSTRAP_TEST_DIR/server.log" 2>&1 &
    echo "$!" > "$BOOTSTRAP_TEST_DIR/pid"
    ;;
  is-active) [[ -f "$BOOTSTRAP_TEST_DIR/pid" ]] && kill -0 "$(cat "$BOOTSTRAP_TEST_DIR/pid")" ;;
  disable) [[ "$*" == 'disable --now faceboard.service' ]]; kill "$(cat "$BOOTSTRAP_TEST_DIR/pid")" 2>/dev/null || true ;;
  *) exit 2 ;;
esac
SH
chmod +x "$HOME/.local/bin/mise" "$tmp/bin/systemctl"
node bin/faceboard-setup.mjs bootstrap | grep -q 'Faceboard 1.0.15'
[[ ! -e "$HOME/.config" && ! -e "$HOME/.local/share" ]]
if [[ $(id -u) == 0 ]]; then echo 'Apply must not run as root'; exit 0; fi
mkdir -p "$HOME/.config/systemd/user"
echo 'existing unit' > "$HOME/.config/systemd/user/faceboard.service"
if node bin/faceboard-setup.mjs bootstrap --apply; then exit 1; fi
grep -qx 'existing unit' "$HOME/.config/systemd/user/faceboard.service"
[[ ! -e "$HOME/.local/share" ]]
rm "$HOME/.config/systemd/user/faceboard.service"
mkdir -p "$HOME/.config/systemd/user/default.target.wants"
ln -s /nonexistent "$HOME/.config/systemd/user/default.target.wants/faceboard.service"
if node bin/faceboard-setup.mjs bootstrap --apply; then exit 1; fi
test -L "$HOME/.config/systemd/user/default.target.wants/faceboard.service"
rm "$HOME/.config/systemd/user/default.target.wants/faceboard.service"
if BOOTSTRAP_FAIL_NPM=1 node bin/faceboard-setup.mjs bootstrap --apply; then exit 1; fi
test ! -e "$HOME/.local/share/faceboard-app"
test ! -e "$HOME/.local/share/.faceboard-bootstrap.lock"
test ! -e "$HOME/.config/systemd/user/faceboard.service"
node bin/faceboard-setup.mjs bootstrap --apply
curl -fsS http://127.0.0.1:2525/health | python3 -c 'import json,sys; assert json.load(sys.stdin)=={"ok":True}'
curl -fsS http://127.0.0.1:2525/ | grep -q 'updates-check'
curl -fsS -H 'X-Faceboard: 1' -H 'Content-Type: application/json' -d '{"action":"status"}' http://127.0.0.1:2525/settings | python3 -c 'import json,sys; x=json.load(sys.stdin); assert x["ok"] and x["capabilities"]["updates"] and not x["capabilities"]["kiosk"] and not x["capabilities"].get("keyboard")'
test -f "$HOME/.local/share/faceboard-app/app/node_modules/faceboard-setup/common/pending/settings/update_inventory.py"
node -e 'const p=process.argv[1];for(const [n,v] of [["faceboard","1.0.15"],["faceboard-ui","1.0.5"]]) { if(require(p+"/"+n+"/package.json").version!==v)process.exit(1); }' "$HOME/.local/share/faceboard-app/app/node_modules"
python3 -c 'import json,sys; x=json.load(open(sys.argv[1])); assert x["dependencies"]["faceboard-setup"].startswith("file:faceboard-setup-")' "$HOME/.local/share/faceboard-app/app/package.json"
cp "$HOME/.config/systemd/user/faceboard.service" "$tmp/unit.before"
if node bin/faceboard-setup.mjs bootstrap --apply; then exit 1; fi
cmp "$tmp/unit.before" "$HOME/.config/systemd/user/faceboard.service"
node bin/faceboard-setup.mjs surface-go2 --apply
cmp "$tmp/unit.before" "$HOME/.config/systemd/user/faceboard.service"
test -f "$HOME/.config/pipewire/pipewire.conf.d/70-surface-buffer.conf"
echo 'Bootstrap real npm install and HTTP smoke passed.'
