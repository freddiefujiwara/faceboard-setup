# Surface device regression and health checks

The device audit is read-only: it does not install packages, start/restart
services, modify volume, trigger Muse, change autologin or inspect browser
profiles, cookies, credentials or user content.

Run from the Surface desktop account:

```sh
python3 tests/device-audit.py --surface-go2
```

Optionally supply the exact existing volume handler source with
`--volume-hook /path/to/handler.py` to report a static cap hint; it never
executes that source. No file content or path is printed by this probe.
The actual sink volume is read from wpctl, not adjusted.

The report checks current user services, loopback Faceboard health,
Node and Python via mise, known package manifest versions, the active
portal Settings.Read response, exact browser readiness timing lines,
volume level and optional cap hint, autologin enable/current account,
current session eligibility and the runtime marker, and Fcitx status.
It prints only statuses, bounded numbers and fixed messages.
Unavailable optional evidence is WARN, not proof of a defect.
A failed Faceboard health check exits 1; otherwise it exits 0.
The script does not verify a real reboot or the exact hardware binding.

## Regression entry points

- `bash tests/setup.sh`: safe preview, temporary home apply and backup; boot
  session guards; volume/wake; portal template guards.
- `bash tests/japanese-osk.sh`: keyboard focus and IME templates.
- `bash tests/tab-focus.sh`: keyboard flicker, external focus policy, wake
  accept/reject and actual temporary Unix socket.
- `python3 tests/device-audit-test.py`: mocked audit classification, privacy
  and status tests.
- `npm run test:all` (once npm packaging is merged): one offline entry point.
- `python3 tests/real-tab-focus.py --replace-external`: opt-in fixture on
  localhost; it replaces an existing external tab and returns home.

## Physical checks (manual)

1. Check Faceboard home after starting the kiosk, then open a local fixture
   external page. Verify home/external switch without duplicate tabs.
2. On the fixture, tap text/password fields and check keyboard opens; blur
   briefly and refocus, then remain blurred over one second. Confirm no
   flicker and that sustained blur hides it.
3. Type nihon and convert 日本. Verify @, 日/英, Esc and Del with the actual
   keyboard (the audit does not type or inspect inputs).
4. Change the physical volume. Confirm actual level/notice and maximum
   200% without altering the current level at setup. Verify volume wakes
   Muse only when idle; during a call check the conversation continues.
5. Reboot only when explicitly authorized and convenient. Check the normal
   autologin path, startup durations and runtime marker. Verify that manual
   login and locked sessions are never bypassed. Do not automate protected
   login or unlock steps.
6. Re-run the read-only audit after any approved hardware change.

## SSH audit and measured regression evidence

The audit accepts both recorded readiness formats, e.g.
`BROWSER_READY_MS=1045` and `BROWSER_READY_MS 1045`, from the current
boot only. Surface measured browser/home readiness 1045/1696 ms.

The default static cap hint reads only the known source path
`~/.local/bin/faceboard-volume-wake.py`; an explicit --volume-hook
overrides it. It recognizes wpctl set-volume with a literal 2.0 limit.
This is not a physical volume test.

SSH may not provide an input context or local graphical session ID.
The audit separately checks the current user's active local seat0
graphical session without printing IDs or usernames, and probes only
the Fcitx5 service state and its exact D-Bus name. Registered service
does not establish Japanese conversion. A missing input context remains
honest uncertainty, not an IME service failure.

On the Surface, `tests/real-tab-focus.py --replace-external` returned
exit 0 and all six markers:
EXTERNAL_OPEN_OK, FOCUS_HOME_OK, FOCUS_EXTERNAL_OK, HOME_REFOCUS_OK,
HOME_CLOSE_EXTERNAL_OK, SLOW_EXTERNAL_HOME_PRIORITY_OK.
