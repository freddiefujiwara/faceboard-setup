# Surface Go 2

Target: Ubuntu 26.04.1 LTS, 4 GB RAM.

## Verified tuning

- Use one Chromium kiosk process. Keep the Faceboard tab open.
- Load an external page in a background tab. Switch when ready.
- Return to Faceboard and close the external tab. Never start Firefox as an external-page handler.
- Use `surface-web-open URL`. The handler starts the kiosk service if it is stopped; it waits for the local controller socket.
- PipeWire audio buffer: 2048 frames at 48 kHz. Keep speaker volume at 100% or less.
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
