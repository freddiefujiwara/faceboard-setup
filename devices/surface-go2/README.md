# Surface Go 2

Target: Ubuntu 26.04.1 LTS, 4 GB RAM.

## Verified tuning

- Use one Chromium kiosk process. Keep the Faceboard tab open.
- Load an external page in a background tab. Switch when ready.
- Return to Faceboard and close the external tab. Never start Firefox as an external-page handler.
- Use `surface-web-open URL`. The handler starts the kiosk service if it is stopped; it waits for the local controller socket.
- PipeWire audio buffer: 2048 frames at 48 kHz. Allow physical volume keys to adjust up to 200%; do not change the current volume at setup.
- Wake: both physical volume keys change volume normally and wake Muse only when a call is not active.
- On-screen keyboard: wvkbd v0.20, mobintl layout, hidden until needed, auto mode, landscape 320, portrait 420, no feedback.
- Screen remains awake while the kiosk runs.
- Mise manages Node and Python. The tested upstream source revisions are in `common/versions.env`. They may be newer than the published npm tarballs.
- The original live device uses user services for Faceboard, Muse, kiosk, and the on-screen keyboard.

## Verify after installation

1. Faceboard starts after login, with one visible browser window.
2. Microphone opens a Muse call; volume keys wake only when idle.
3. Speak and listen. Captions stay at the bottom and expire after five seconds.
4. External pages show a preparation message; return closes the external tab.
5. Test passwords and search input with the touch keyboard.
6. Check PipeWire for errors and confirm that the device still has free RAM.

## Next work

The complete scripts for the Chromium controller, Muse wake service, volume key
binding and keyboard build are being reviewed from the actual device. Do not
treat this initial profile as a complete driver or pairing installer.

## Kiosk controller changes

The device test confirmed that the cursor is hidden on the Faceboard home page
and horizontal swipe does not navigate back or forward. The pending helpers
in `kiosk-tuning.mjs` record the Chromium flags and home-only CSS. Pass the
Faceboard URL as Chromium's initial URL instead of about:blank. After Chrome
DevTools connects, read the actual home document URL and readyState. Skip
Page.navigate only when home is ready; otherwise navigate and wait. Keep the
external page separate, and do not inject the home CSS on external pages.
Log BROWSER_READY_MS and HOME_READY_MS from the same monotonic start time.

On the device the old start took about 27 seconds (04:58:24–04:58:51).
The direct-start test also took about 27 seconds (05:00:37–05:01:04):
BROWSER_READY_MS=25932, HOME_READY_MS=26320, TWO_TAB_READY. This confirms
the direct-start path, not a large speed improvement. The full controller
is still not in this repository.

## Boot-only login restoration (pending reboot verification)

`pending/restore-boot-session` is a template only. It does not authenticate,
change GDM settings or unlock a session. It restores an already authenticated
local GDM autologin session only under these conditions:

- The session belongs to the current non-root UID, is on seat0, is local,
  unlocked and has the gdm-autologin service.
- Initial boot uptime is below 90 seconds. An atomic runtime marker limits
  the attempt to once per boot; wait 20 seconds.
- Final uptime is below 120 seconds and the same session still meets all
  conditions. The currently active session must be a GDM greeter, not
  another user's session. Only then call loginctl activate.

The template is deliberately not installed by setup.sh and has no enabled
service. The mock tests exercise the guards. Review on a clean device and
verify a real reboot before enabling it. Never use it to bypass a manual
lock or login.

## Labwc portal startup tuning (opt-in)

On the tested Labwc desktop (`labwc:wlroots`), the default portal
selection `default=wlr;*` attempted to activate the GNOME portal and
timed out after 25 seconds. Selecting GTK alone or masking the GNOME
service did not solve it. The verified fix uses the GTK portal and
keeps GNOME Keyring in a dedicated per-user backend directory.
It does not mask GNOME, change system descriptors, or disable security
services. The Labwc-specific Inhibit portal is not selected; screen
wake behavior is managed separately by the kiosk.

Use this only for an account dedicated to Labwc, not a shared GNOME
desktop account. Roll back before switching its desktop environment.
The helper refuses a non-Labwc desktop or an existing conflicting
configuration. It does not install packages or restart services.

```sh
bash devices/surface-go2/pending/labwc-portal/apply.sh
bash devices/surface-go2/pending/labwc-portal/apply.sh --apply
systemctl --user daemon-reload
systemctl --user restart --no-block xdg-desktop-portal.service
```

Verify Settings.Read:

```sh
time gdbus call --session --dest org.freedesktop.portal.Desktop \
  --object-path /org/freedesktop/portal/desktop \
  --method org.freedesktop.portal.Settings.Read org.freedesktop.appearance color-scheme
```

The actual Surface test returned in 0.074s. Chromium home readiness
improved from 26.31s to 1.485s; browser readiness was 0.938s.
The earlier GNOME service mask was removed. Do not add a service mask.

Rollback the unchanged managed files and restart the portal:

```sh
bash devices/surface-go2/pending/labwc-portal/apply.sh --rollback
systemctl --user daemon-reload
systemctl --user restart --no-block xdg-desktop-portal.service
```

If the helper refuses an existing or edited configuration, review it
manually. Never delete another application's settings. The script only
removes an unchanged installation that it owns; its configuration and
symlink paths are listed in the script. This opt-in helper is not part
of the default setup.sh installation.

## Local settings

The pending common settings adapter is documented in
[common settings](../../common/pending/settings/README.md).
The actual Chromium controller must call `kioskMode` and
`applyKioskMode` with the user's config when launching Chrome. Use `homeCss(document,
mode)` to hide the cursor only when kiosk mode is on. Pass the same
mode file to Faceboard with `--display-mode-file` so the entire page
(including the settings panel) uses the correct cursor policy.
This preserves the existing profile and tab controller.
Only after this is verified, set `FACEBOARD_SETTINGS_KIOSK_READY=1`
in the Faceboard user service. The settings screen can then switch mode.
The basic setup still does not install or restart services.

Use the reviewed `pending/settings-controller-mode.py` to prepare a
separate controller file from the known live Surface controller. The
script refuses unexpected source and never overwrites the original.
Test the staged controller and compare it before selecting it in the
local service. The server stylesheet replaces the blocked inline cursor
style.

### Normal desktop mode (touch operation)
Kiosk uses the managed two-tab Chromium profile. Normal mode launches a
separate, ordinary Chromium profile without remote debugging or the
Muse tab controller. The Faceboard home page is its start page. Login
state stays in the manual profile. Closing the browser leaves the desktop available. The desktop menu has a Browser entry for opening a normal browser window.
Its home button points to Faceboard; use the reviewed profile helper with
--home while Chromium is stopped if applying this to an existing manual profile.
Returning to kiosk restarts the managed browser only.

Use the pending `desktop-controls.py` template to stage Labwc
`rc.xml` and `menu.xml` in a new directory; review and back up both originals
before installing the staged files. Install the `desktop-osk` helper to an
absolute executable path and pass that path to the staging script.
Set the desktop user's GTK button layout to `menu:minimize,maximize,close`
and reload Labwc without terminating the graphical session. Do not force
a second titlebar on Chromium. The new manual profile requests system
decorations with its own browser preference. The native window menu
offers Show keyboard and Hide keyboard. Without CDP in manual mode, the opt-in touch-device auto watcher
uses only Fcitx focus state. Manual Hide is respected until focus leaves
and returns. The watcher never logs input. The native window-list menu can be unreliable on older Labwc. The optional
Waybar task list below gives normal mode a touch-friendly recovery path.

Verify a single titlebar, maximize/restore/minimize, window-list recovery,
manual keyboard show/hide, address bar input, and returning to kiosk
on the real tablet. Do not enable the touchscreen keyboard on ThinkPad
or other keyboard-equipped computers by default.

Install `desktop-osk-auto.py` and its user service only on the touch
profile after verifying the installed Fcitx DebugInfo method exposes
focus state. Use the optional `foot/foot.ini` with 18-point text. The
Labwc menu uses 18-point font for touch operation.


### Optional normal-mode taskbar

On a dedicated Faceboard Labwc account, install Waybar. The vendor service
must not start automatically in kiosk. Use the separate mode-aware user
service instead. Missing or invalid mode configuration keeps the taskbar
hidden. Review these commands and back up any existing custom files first.

```sh
sudo apt-get install --no-install-recommends waybar
systemctl --user mask --now waybar.service
p=devices/surface-go2/pending
install -Dm755 "$p/desktop-taskbar.py" "$HOME/.local/bin/faceboard-desktop-taskbar.py"
install -Dm644 "$p/desktop-taskbar.service" "$HOME/.config/systemd/user/faceboard-desktop-taskbar.service"
install -Dm644 "$p/waybar/config.json" "$HOME/.config/faceboard/waybar/config.json"
install -Dm644 "$p/waybar/style.css" "$HOME/.config/faceboard/waybar/style.css"
systemctl --user daemon-reload
systemctl --user enable --now faceboard-desktop-taskbar.service
```

Verify on the live device: enter normal mode, minimize Chromium or
Foot, tap its taskbar item, and confirm the window returns. Switch back
to kiosk and check that Waybar disappears. Only after this succeeds, use
`desktop-controls.py --taskbar` to stage updated menu files without the
old window-list entry. The test script checks the policy and package
contents; it does not replace this physical touch test.

For rollback, disable and stop the Faceboard taskbar service, restore
the backed-up menu, and reload Labwc. Unmask the vendor Waybar service
only if it was enabled before this setup. This is opt-in and does not
change the default setup.sh profile.
