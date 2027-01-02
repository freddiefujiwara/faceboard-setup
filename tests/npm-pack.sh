#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
npm pack --pack-destination "$tmp" --json > "$tmp/pack.json"
name=$(node -p 'JSON.parse(require("fs").readFileSync(process.argv[1],"utf8"))[0].filename' "$tmp/pack.json")
node - "$tmp/pack.json" <<'JS'
const fs=require('fs'), assert=require('assert');
const files=JSON.parse(fs.readFileSync(process.argv[2],'utf8'))[0].files.map(f=>f.path);
for(const file of ['bin/faceboard-setup.mjs','setup.sh','install.sh','common/bootstrap.sh','tests/bootstrap.sh','tests/installer.sh','tests/desktop-install-test.py','tests/desktop-packages.sh','common/desktop/install.sh','common/desktop/browser.py','common/desktop/configure.py','common/desktop/session-watch.py','common/versions.env','common/home/.config/systemd/user/faceboard.service','devices/surface-go2/home/.config/pipewire/pipewire.conf.d/70-surface-buffer.conf','devices/surface-go2/pending/japanese-osk/deskintl.patch','devices/surface-go2/pending/japanese-osk/programming.patch','devices/surface-go2/pending/tab-focus/surface-web-focus','tests/real-tab-focus.py','tests/tab-focus.sh','tests/device-audit.py','tests/device-audit-test.py','common/pending/settings/faceboard-settings','common/capabilities/faceboard-capability','common/capabilities/install.sh','common/capabilities/README.md','devices/surface-go2/pending/chromium-controller/faceboard-chromium.mjs','devices/surface-go2/pending/chromium-controller/install.sh','devices/surface-go2/pending/chromium-controller/README.md','tests/chromium-controller.test.mjs','tests/chromium-target-close.test.mjs','devices/surface-go2/pending/chromium-controller/target-close.mjs','devices/surface-go2/pending/chromium-controller/public-text.mjs','devices/surface-go2/pending/chromium-controller/capability-server.mjs','tests/chromium-capabilities.test.mjs','tests/tab-catalog.test.mjs','tests/manual-targets.test.mjs','devices/surface-go2/pending/chromium-controller/manual-targets.mjs','devices/surface-go2/pending/chromium-controller/tab-catalog.mjs','tests/capabilities-test.py','common/pending/settings/voice_provider.py','common/voice/install.sh','common/voice/faceboard-gemini.service','tests/voice-provider-test.py','tests/voice-package.sh','common/pending/settings/update_inventory.py','common/pending/settings/update_apply.py','tests/update-apply-test.py','tests/update-inventory-test.py','tests/device-settings-test.py','tests/settings-controller-mode-test.py','tests/desktop-controls-test.py','tests/desktop-osk-auto-test.py','tests/osk-launch-test.py','devices/surface-go2/pending/japanese-osk/launch-osk.py','devices/surface-go2/pending/desktop-osk-auto.py','devices/surface-go2/pending/desktop-osk-auto.service','devices/surface-go2/pending/foot/foot.ini','tests/osk-build.sh','tests/chromium-system-frame-test.py','devices/surface-go2/pending/chromium-system-frame.py','devices/surface-go2/pending/desktop-controls.py','devices/surface-go2/pending/desktop-osk','devices/surface-go2/pending/settings-controller-mode.py','tests/device-audit.md','tests/all.sh','common/dev-pipeline/install.sh','common/dev-pipeline/pipeline.py','common/dev-jobs/pipeline_fixture.py','common/dev-jobs/worker.py','common/dev-jobs/faceboard-dev-job','common/dev-model/model_loop.py','common/dev-model/pr_contract.py','common/dev-runner/runner.py','common/dev-runner/fixture-adapter.py','tests/dev-worker-pipeline-test.py','tests/desktop-taskbar-test.py','devices/surface-go2/pending/desktop-taskbar.py','devices/surface-go2/pending/desktop-taskbar.service','devices/surface-go2/pending/waybar/config.json','devices/surface-go2/pending/waybar/style.css','devices/surface-go2/pending/japanese-osk/WVKBD-LICENSE']) assert(files.includes(file),file);
for(const file of ['common/dev-local/install.sh','common/dev-local/INSTALL.md','common/dev-local/local_worker.py','common/dev-local/faceboard-dev-local-job','common/dev-trial/trial.py','common/dev-trial/run_trial.py','common/dev-trial/publish_trial.py','common/dev-model/model_loop.py','common/dev-model/pr_contract.py','common/dev-github/broker.py','tests/dev-local-installed-test.py']) assert(files.includes(file),file);
for(const file of ['common/dev-local/install-verified.py','tests/dev-local-verified-test.py']) assert(files.includes(file),file);
for(const file of ['common/dev-shell/probe.py','common/dev-shell/probe-adapter.py','common/dev-shell/README.md','tests/dev-shell-probe-test.py']) assert(files.includes(file),file);
for(const file of ['common/dev-shell/shell_trial.py','common/dev-shell/shell-trial-adapter.py','common/dev-shell/SHELL-TRIAL.md','tests/dev-shell-trial-test.py']) assert(files.includes(file),file);
for(const file of ['common/dev-local-v3/install.sh','common/dev-local-v3/README.md','tests/dev-local-v3-install-test.py','tests/dev-local-failure-test.py']) assert(files.includes(file),file);
for(const file of ['common/dev-local-v2/install.sh','common/dev-local-v2/local_worker.py','common/dev-local-v2/faceboard-dev-local-job','common/dev-local-v2/README.md','tests/dev-local-v2-test.py','tests/dev-local-v2-install-test.py']) assert(files.includes(file),file);
assert(files.every(f=>!f.startsWith('.git')&&!f.startsWith('.github/')));
JS
mkdir "$tmp/consumer" "$tmp/home"
npm install --prefix "$tmp/consumer" --omit=dev --ignore-scripts --no-audit --no-fund "$tmp/$name"
cd "$tmp/consumer"
HOME="$tmp/home" npx --no-install faceboard-setup --help
HOME="$tmp/home" npx --no-install faceboard-setup surface-go2
HOME="$tmp/home" npx --no-install faceboard-setup bootstrap
HOME="$tmp/home" npx --no-install faceboard-setup desktop
HOME="$tmp/home" npx --no-install faceboard-setup dev-local
if HOME="$tmp/home" npx --no-install faceboard-setup dev-shell probe > "$tmp/probe.json"; then probe_status=0; else probe_status=$?; fi
node - "$tmp/probe.json" "$probe_status" <<'JS'
const assert=require('assert'), fs=require('fs');
const p=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
assert.deepStrictEqual(Object.keys(p).sort(),['apparmor','code','dependencies','ready','version']);
assert.strictEqual(p.version,1);
assert.deepStrictEqual(Object.keys(p.dependencies).sort(),['bwrap','git','prlimit','python3']);
assert(Object.values(p.dependencies).every(x=>typeof x==='boolean'));
if(p.ready) assert(Object.values(p.dependencies).every(Boolean));
assert.strictEqual(p.ready,p.code==='available');
assert.strictEqual(Number(process.argv[3]),p.ready?0:1);
JS
if HOME="$tmp/home" npx --no-install faceboard-setup dev-shell probe --apply; then exit 1; else test "$?" = 2; fi
if HOME="$tmp/home" npx --no-install faceboard-setup dev-shell trial --approval "$tmp/missing" --source "$tmp/missing-repo" --candidate "$tmp/missing-candidate" > "$tmp/trial.json"; then exit 1; else test "$?" = 1; fi
node -e 'const a=require(process.argv[1]);if(a.ok!==false)process.exit(1)' "$tmp/trial.json"
test -z "$(ls -A "$tmp/home")"
HOME="$tmp/home" npx --no-install faceboard-setup --docs surface-go2 | grep -q 'Surface Go 2'
if HOME="$tmp/home" npx --no-install faceboard-setup thinkpad; then exit 1; fi
if [[ $(id -u) != 0 ]]; then
  HOME="$tmp/home" npx --no-install faceboard-setup surface-go2 --apply
  test -f "$tmp/home/.config/systemd/user/faceboard.service"
  test -f "$tmp/home/.config/pipewire/pipewire.conf.d/70-surface-buffer.conf"
  test ! -e "$tmp/home/.config/faceboard"
  HOME="$tmp/home" npx --no-install faceboard-setup dev-local --apply
  test -x "$tmp/home/.local/bin/faceboard-dev-local-worker"
  test -x "$tmp/home/.local/bin/faceboard-dev-local-job"
  "$tmp/home/.local/bin/faceboard-dev-local-worker" --help | grep -q -- "--approval"
  "$tmp/home/.local/bin/faceboard-dev-local-worker" review-diff --help | grep -q -- "--approval"
  "$tmp/home/.local/bin/faceboard-dev-local-worker" publish --help | grep -q -- "--approved-digest"
  test ! -e "$tmp/home/.config/faceboard"
  HOME="$tmp/home" npx --no-install faceboard-setup dev-local-v2 --apply
  test -x "$tmp/home/.local/bin/faceboard-dev-local-job-v2"
  test -x "$tmp/home/.local/bin/faceboard-dev-local-worker-v2"
  HOME="$tmp/home" npx --no-install faceboard-setup dev-local-v3 --apply
  test -x "$tmp/home/.local/bin/faceboard-dev-local-worker-v3"
  "$tmp/home/.local/bin/faceboard-dev-local-worker-v3" --help | grep -q -- "--approval"
  test -x "$tmp/home/.local/bin/faceboard-dev-local-job"
  test -x "$tmp/home/.local/bin/faceboard-dev-local-worker"
  test ! -e "$tmp/home/.config/faceboard"
fi
