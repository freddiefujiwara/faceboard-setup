# Device settings (opt-in template)

Use the same Faceboard settings screen on every device.
The Faceboard server runs this command as the local desktop user.
The command must not run as root. It receives JSON on stdin.
Do not expose the Faceboard server to the network.

- Wi-Fi: list access points and connect to an open or personal WPA network.
  NetworkManager must allow the desktop user to manage Wi-Fi.
  The password goes through a private terminal. It is not in the command line.
  No password is logged or written by this helper.
- App restart: restart only the active local `faceboard.service`.
- Kiosk: write the user's display mode to
  `$XDG_CONFIG_HOME/faceboard/kiosk-mode.json` (or ~/.config).
  The mode is only enabled when the launcher reads this file and
  `FACEBOARD_SETTINGS_KIOSK_READY=1` is set on the Faceboard service.
  The helper then restarts only `faceboard-kiosk.service`.
  Leave the capability off until the device launcher supports the mode.

## Manual review and install (not part of default setup)

Use a Faceboard version that supports `--settings-command`.
Install the file to a stable local path and make it executable.
Set that absolute path as the Faceboard service's settings command.
Pass the matching absolute mode file with `--display-mode-file` so
Faceboard hides the cursor in kiosk mode and shows it in normal mode.
The same file must be read by the Chromium launcher.
The service must still only bind to 127.0.0.1.
Do not change existing services until the helper and launcher are reviewed.

The surface pending kiosk tuning module documents how to read the mode.
The complete live Chromium controller is not included in this repository.
Test its integration on the actual device before enabling the kiosk capability.
When the mode is off, open the same home URL using a separate manual
Chromium profile without remote debugging and without kiosk flags.
Do not switch desktop sessions, change autologin, or stop the display manager.

A network change can interrupt remote access. On the physical tablet,
perform the connection test from the touch screen with a test hotspot.
Verify that saved networks survive a reboot and the keyboard can enter
the password. Enterprise Wi-Fi, WEP, hidden SSIDs, and captive portals are
not supported in this first version.

The tests use a local fake NetworkManager/systemd boundary. They never
change the host Wi-Fi, run systemd, or restart a real device.

Touch tablets may opt in to keyboard modes with `FACEBOARD_SETTINGS_OSK_READY=1`
only after installing the reviewed Surface launcher and keyboard service.
The setting is persisted locally in keyboard-mode.json. Code, simple and
none restart only surface-osk; unsupported devices do not show the control.

## Updates

Keep `update_inventory.py` beside `faceboard-settings`. The settings card
checks local package metadata and the published npm versions only when
the user selects Check. The Faceboard process supplies its own trusted
package root (`FACEBOARD_APP_ROOT`) to the helper. Source preview builds
can have the same package version as an older npm release.

mise checks the active Node major and Python major/minor series. APT
shows candidates from the local package cache, not a fresh security
scan. Chromium uses the installed Snap or APT package, not an uninstalled transitional package. A missing package or a failed check is shown as unknown.
Check does not execute upgrades. On the managed user installation, Update
accepts only the displayed exact versions of known packages. npm and mise
updates stay within supported release lines. Node uses the reviewed service
pin; Python requires a simple exact global pin. mise uses its official
signature-verifying self-update without updating plugins.
The local user service stages and verifies updates, restarts Faceboard,
checks its health, and restores the previous configuration on failure.
APT, Snap, OS and Muse SDK remain check-only. No sudo or SDK pairing changes.

## Sound and brightness

The adapter reads and changes only the default PipeWire audio sink (0–200%)
and the unambiguous internal display backlight (5–100%). It uses the desktop
user's existing permissions or the active local logind session; no sudo,
new groups, extra packages, permission changes, or hardware writes at setup.
Missing capabilities are hidden. The actual level is read back after each
change. On a device without an accessible internal backlight, brightness
is not offered.

## OS theme

When `gsettings` can read the GNOME interface settings, the adapter
reports the OS theme (`osTheme`: `light` or `dark`) in status and
accepts an `osTheme` change. Dark sets `color-scheme` to
`prefer-dark` and the matching `-dark` GTK theme variant (falling
back to `Yaru-dark`); light sets `prefer-light` and strips the
`-dark` suffix. The change is read back, and a failure restores the
previous values. Faceboard follows the reported OS theme for its own
display. Devices without readable GNOME settings do not offer the
control.
