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

npm packaging of a complete setup command can be considered when the
controller and remaining installers are reviewed. The current entry point
is setup.sh; npm distribution would not install a complete device today.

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
