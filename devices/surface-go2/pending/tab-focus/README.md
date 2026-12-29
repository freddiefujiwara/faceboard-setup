# External tab focus and wake regression tests

The full kiosk controller is not included. This pending policy model and
socket client describe the integration contract; the default setup does
not activate them.

- The running Unix stream socket is `$XDG_RUNTIME_DIR/faceboard-chromium.sock`.
  The client writes a newline-terminated request and shuts down the write
  side. The server responds OK or ERROR followed by newline.
- Only FOCUS_HOME and FOCUS_EXTERNAL are reserved focus commands.
  `surface-web-focus home|external` does not start a service, open a URL
  or access browser/profile data. The timeout is three seconds.
- Focus home increments the focus generation and activates the existing
  home tab without closing external. A delayed external load may remain
  available, but may not steal focus after a newer home focus. Focus external
  activates that existing external tab; absent external returns ERROR.
- Normal URL navigation still replaces the old external tab. The normal
  home URL route closes external. At most home plus one external tab.
- Change volume independently. Wake Muse only when the existing overlay
  has an enabled microphone icon (not the active stop button). On HTTP 200
  from the wake press, asynchronously focus home; rejected/missing/active
  controls never switch focus. Avoid concurrent duplicate wake requests.
- OSK focus polling shows immediately and waits 1000ms of sustained blur
  before hiding; focus returning cancels the pending hide. Keep one
  non-overlapping poll at 400ms and use the visible tab only.

Surface device verification: startup 3.119s and EXTERNAL_OPEN_OK,
FOCUS_HOME_OK, FOCUS_EXTERNAL_OK, HOME_REFOCUS_OK were observed.
The local test script below has not been run on the physical device.

## Regression tests

Run the synthetic model, real temporary Unix socket and keyboard
focus tests without a live Muse call:

```sh
bash tests/tab-focus.sh
```

For an installed, running kiosk, close or save work in its external tab.
The opt-in script will replace that tab with an HTTP fixture on 127.0.0.1
and return to home when finished. It observes only the fixture's visibility
boolean, never input values, cookies or account data.

```sh
python3 tests/real-tab-focus.py --replace-external
```

It runs URL open, home/external focus, home refocus, normal home closure,
missing-external rejection, and priority during a slow localhost load.
It does not place an actual voice call or infer OSK visibility from focus
alone. For the physical keyboard regression, add `--keyboard-hold 60` to the command
and tap the local fixture's text field, briefly blur and refocus within one second (no keyboard flicker),
then blur for more than one second (keyboard hides). On an active call,
press a volume key and check the call continues. Hardware confirmation is
separate from the mock tests.
