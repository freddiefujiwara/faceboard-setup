# Faceboard Setup

Set up Faceboard on different devices.

- `common/`: shared Faceboard versions and service.
- `devices/surface-go2/`: Surface Go 2 setup and tuning.
- `devices/thinkpad/`: ThinkPad profile (not ready yet).

## Current status

This is the first reviewed setup draft. The Surface Go 2 profile records
tested settings from the device. It is not yet a complete clean-install
recipe. The Chromium controller, Muse SDK pairing, volume/wake and
keyboard build still need individual review and a clean-device test.

Do not add private keys, pairing files, passwords, access tokens, private
IP addresses, or browser profiles to this repository.

## Clean Ubuntu: common bootstrap

Start once from a fresh Ubuntu user account with an internet connection.
Download the release installer and run it:

```sh
curl -fsSL -o faceboard-install.sh https://raw.githubusercontent.com/freddiefujiwara/faceboard-setup/v0.1.17/install.sh
bash faceboard-install.sh --apply
```

The installer prepares missing base packages, mise, Node.js and Python.
If curl is missing, download the same file with wget.
It verifies the pinned mise binary against the release checksum and does not
change existing global tool versions or shell settings.
Only missing Ubuntu packages can ask for administrator authentication.
The command requires the matching npm release; do not run it before that release.

If mise and Node are already installed, use the npm entry point instead:

```sh
mise use -g node@24.24.0 python@3.14.11
npx faceboard-setup@latest bootstrap --apply
```

Omit `--apply` to preview. The command installs the exact published
Faceboard version, the local settings helper, and a user systemd service.
It starts Faceboard and checks its local health. Open
`http://127.0.0.1:2525/` in your browser.

The npm bootstrap refuses any existing Faceboard service or app directory.
That base does not use sudo or change the desktop. Surface and ThinkPad
can share it. The standalone installer also installs Labwc, Waybar, foot and Chromium (Snap).
It prepares the new Labwc profile and starts Faceboard on the next Labwc
login. It does not change the existing login manager or autologin policy.
On a server with no graphical login manager, start Labwc from a local
console after login. Wi-Fi migration, tablet keyboard, AI pairing and the
external-tab controller remain separate device-specific steps.

For a console-only base, pass `--apply --core-only`. Add the desktop later
with the installed command `~/.local/share/faceboard-app/app/node_modules/.bin/faceboard-setup desktop --apply` (run using mise Node).
The default desktop is kiosk. Normal mode opens a separate browser and
shows Waybar; the user's regular Chromium profile is never replaced.
New Labwc profiles use 44 px titlebar buttons with 6 px spacing for touch.
A new Faceboard config directory is private (mode 0700), independent of
the usual shared umask. Existing directory permissions are not changed.
A device-profile apply keeps the bootstrap service.

## Usage

Preview the configuration without making any changes:

```sh
./setup.sh surface-go2
```

Apply the reviewed files to your own account:

```sh
./setup.sh surface-go2 --apply
```

Existing files are backed up. A clean-machine install is a separate step;
the setup does not remove other browser packages, change SSH, or restart
the OS. Read each device README before applying changes.

The Surface profile now also contains pending, separately tested boot-session
and Chromium tuning helpers. These are not automatically installed. Device
reboot verification and the full controller are still pending.

## npm command

Use Linux with Node.js 24 and Bash.

```sh
npx faceboard-setup@latest --list
npx faceboard-setup@latest --docs surface-go2
npx faceboard-setup@latest surface-go2
npx faceboard-setup@latest surface-go2 --apply
```

The device-profile default is dry-run. Its apply command copies the same reviewed files
as setup.sh and backs up existing files. It does not start services,
install npm dependencies or the Muse SDK, change pairing, install the
pending touchscreen or kiosk helpers, or provision a complete machine.
ThinkPad is not ready; it is intentionally rejected. Use
`npx faceboard-setup@latest --path` to find the installed templates.
The command has no runtime npm dependencies or install scripts.
The regression scripts are included; opt in to real-device tests only
when the required kiosk controller is already installed.

### Run all package checks

From the repository or the installed directory reported by --path:

```sh
npm run test:all
```

This runs the CLI, setup preview and backup, boot/session guards, volume
notice and wake, Labwc portal templates, OSK focus, Unix socket/tab focus,
read-only device audit classification, and clean npm package install tests. The separate CI workflow also checks
that the keyboard patch applies to the pinned upstream wvkbd source.
The physical-device opt-in localhost fixture is
`python3 tests/real-tab-focus.py --replace-external`; it is not included
in automatic tests. On the installed device, run the read-only health audit
with `python3 tests/device-audit.py --surface-go2`. See
`tests/device-audit.md` for the full physical regression checklist.

The wvkbd layout patch retains its upstream GPL v3.0 license; see
`devices/surface-go2/pending/japanese-osk/WVKBD-NOTICE.md`.
No wvkbd executable is included. The original setup files have no
declared license.

## Volume notice (pending)

The common Linux helper `common/pending/faceboard-volume-notice` reads the
actual PipeWire sink level with wpctl after a successful audio adjustment.
It rounds to a percentage, clamps it to 0–200, and shows 消音 when muted.
It posts a short notice to the local Faceboard /notice endpoint. Audio
commands and Muse wake behavior remain independent. A failed volume read,
unsupported notice endpoint or network failure does not stop the handler.

After a successful existing volume change, call this helper, for example:

```sh
if wpctl set-volume -l 2.0 @DEFAULT_AUDIO_SINK@ 5%+; then
  # Keep the existing idle-only Muse wake handling here, unchanged.
  /path/to/faceboard-volume-notice
fi
```

The helper does not change the volume or wake Muse itself. The 200%
upper limit applies when a user changes volume; do not change the current
volume as part of installation. Run it for
volume down and mute after the existing change succeeds as well. It is
shared across Linux devices and does not add a device-specific face to
the initial screen. Do not install or enable it until a Faceboard release
supports /notice and the real device's volume/wake binding is reviewed.

### Wake only when idle (pending binding)

The active-call stop button uses the same ID (microphone) as the idle
wake button. Do not use the ID or enabled flag alone to decide whether
to wake Muse. The idle button also has the microphone icon. The stop
button (×) does not. The shared pending predicate
`common/pending/faceboard_volume_wake.py` checks a single matching button,
requires the microphone icon and requires enabled to be the boolean true.
Missing, malformed or ambiguous overlay data returns false.

An existing volume-key handler should change the audio level regardless of
call state. After a successful volume change, use the predicate with the
current /overlay response before attempting its existing idle wake action,
and send the volume notice independently. If the overlay request fails,
do not wake; the volume control and notice still work. Do not press the
stop button as a wake action. This repository does not install or enable
the device's key binding.

The Surface test confirmed that the new guard prevents a volume press
from ending an active call. Only the predicate and mocked behavior are
tested by this repository; the hardware-specific handler is still pending.

## Local settings (pending)

See [device settings](common/pending/settings/README.md).
The command handles Wi-Fi, kiosk mode and Faceboard restart. It is an
opt-in template. No settings command or kiosk integration is installed
by the default setup. A real-device test is still required.

## Optional Gemini Live voice

Keep the existing Muse service. The independently published
[faceboard-gemini](https://github.com/freddiefujiwara/faceboard-gemini)
package is pinned to version 0.1.15 in `common/versions.env`.
Use Node.js 24 from mise. On the desktop install `pulseaudio-utils`
if `parec` and `pacat` are missing.

End any active voice call and select Muse before installing or updating.
Save a copy of the previous voice package directory for rollback.

```sh
npm install --prefix ~/.local/share/faceboard-voice --ignore-scripts --save-exact faceboard-gemini@0.1.15
faceboard-setup voice --apply
```

This only installs the optional voice service and does not start a call.
Open Faceboard settings, choose Gemini Live, paste your own API key if
needed, and save. Switch back to Muse in settings. The setup does not
change your Muse pairing or start Gemini. Only one voice service runs at
a time. Existing Gemini keys are unchanged.

If a later update fails, select Muse, stop Gemini, and restore the saved
voice package directory (or reinstall the previous exact package release).
The Faceboard server and its settings can remain unchanged.

On Surface, Gemini can search Google and open a requested website using
the existing browser helper. Search needs a supported Google account
and quota. Set FACEBOARD_GEMINI_SEARCH=0 in the voice service environment
to disable search without disabling the local Faceboard tools.

## Optional local capability helper

See [local capabilities](common/capabilities/README.md). It is opt-in;
older browser controllers are not changed or accessed.

### Upgrade the reviewed Surface controller

Keep Muse selected and end the current call. The following commands
use the installed 0.1.17 package and do not restart any service:

```sh
faceboard-setup capabilities --apply
bash "$HOME/.local/share/faceboard-app/app/node_modules/faceboard-setup/devices/surface-go2/pending/chromium-controller/install.sh" --upgrade-reviewed
```

The second command refuses an unknown controller. It keeps a private
backup of the original before replacing it. Review the result and
restart the kiosk separately. Then run
`~/.local/bin/faceboard-capability discover`. This reports only which
capabilities are ready. Configure the exact public URLs and named login
tools locally as described in the [capability guide](common/capabilities/README.md).
The private URLs and credentials must never be added to this repository.
Drive is off by default; consent and token refresh are not yet provided.

## Optional development job fixture

See [development job fixture](common/dev-jobs/README.md). Install the fixed
client and isolated fixture worker with `faceboard-setup dev-jobs --apply`.
Nothing is started by the installer. This is a local synthetic test only;
it never executes arbitrary shell commands, authenticates to GitHub or
creates a real PR. A separately approved isolated runner and restricted
transport are needed for real development jobs.

## Optional Surface-local README development

The separate [local development guide](common/dev-local/INSTALL.md)
explains setup, private approvals and operator review. Install the fixed
worker with `faceboard-setup dev-local --apply` only after review.
The default command is a dry run. No service starts automatically.
This worker uses the approved public README only; it needs no ze server.
It never executes repository code. Publishing an approved PR requires
the operator's separate diff and digest approval. The voice adapter can
report job status and the verified PR URL. It cannot merge or deploy.

Use the existing login only on explicit operator approval. A versioned Mise
GH binary may have a group-writable parent directory. The trusted broker
refuses that path. An operator can copy the reviewed executable into a
private directory (mode 0700) and verify that the bytes match, without
changing the Mise installation or copying the token. The private
executable is then supplied by absolute `--gh-path`.

## Optional isolated shell readiness check

Run `faceboard-setup dev-shell probe` as the unprivileged operator.
It checks whether the reviewed Bubblewrap isolation can run on this Linux
device, using temporary synthetic data only. It returns a small JSON report.
It does not install packages, start a worker, access credentials, change
AppArmor, or run repository code. See the
[shell isolation readiness guide](common/dev-shell/README.md).

### Approved isolated shell trial

This command validates an operator-approved candidate in a private, offline sandbox.
It does not run repository code or create a commit or pull request.
See [the shell trial guide](common/dev-shell/SHELL-TRIAL.md).

### Start the one approved local development job

Install the optional local v2 worker alongside v1; see the [v2 guide](common/dev-local-v2/README.md).
For an existing v2 install, the [v3 worker migration](common/dev-local-v3/README.md) adds a larger, still bounded README trial and fixed failure diagnostics without replacing the v2 helper.
Only a previously approved job can be started. Voice submits no task arguments.
