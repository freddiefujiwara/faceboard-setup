# Japanese touchscreen keyboard
On the Surface, wvkbd v0.20 deskintl and Fcitx5/Mozc were tested. Using
wvkbd's `--auto` with Fcitx5 conflicts over Wayland input-method-v2.
Without `--auto`, Japanese conversion worked: the user typed nihon and
converted it to 日本. With a CDP focus-based keyboard controller, the
user also confirmed automatic open and close.

The pending directory `japanese-osk/` contains templates, a focus
helper and a compact layout patch. It does not automatically install or
change the user's configuration. Use a Labwc desktop session, not a
headless process.

1. Install Fcitx5 and Mozc: `sudo apt install --no-install-recommends fcitx5 fcitx5-mozc`.
2. Install `faceboard-ime.service` as
   `~/.config/systemd/user/faceboard-ime.service` and
   `org.fcitx.Fcitx5.service` as
   `~/.local/share/dbus-1/services/org.fcitx.Fcitx5.service`, then run
   `systemctl --user daemon-reload`. Do not enable the unit for
   `default.target`: Fcitx5 must start inside the Labwc session (the
   session watcher starts it after `WAYLAND_DISPLAY` is imported), and
   the D-Bus service file routes activation to the same unit. A
   D-Bus-activated copy without `WAYLAND_DISPLAY` cannot serve Wayland
   text-input and blocks the unit by owning `org.fcitx.Fcitx5` first;
   the unit also removes such a stale copy before starting. On an
   existing install, replace the old hand-written unit (back it up
   first) and disable any `default.target` enablement.
3. Review the templates for `~/.config/fcitx5/profile` and
   `~/.config/fcitx5/config`. Back up existing files and merge only
   the required items. The default layout is US, with Mozc as default
   input method and Control+space / Hiragana_Katakana as triggers.
4. Build the pinned upstream wvkbd v0.20 source in a separate checkout.
   The source commit is 6b41504a0cb58fd1163fa44692398fbd61f8905f.
   Build the binary directly (`make LAYOUT=deskintl wvkbd-deskintl`)
   rather than the manpage target. The compact-layout patch removes
   two function-key rows, adds @ and 日/英, and keeps Esc and Del;
   its physical keys still need confirmation. Before building the
   compact layout, run `git apply --check /path/to/deskintl.patch`
   and then `git apply /path/to/deskintl.patch` at the pinned revision.
5. Install the reviewed binary as `~/.local/bin/wvkbd-programming-v0.20`.
   Install `launch-osk.py` as `~/.local/bin/faceboard-launch-osk.py`.
   Back up any existing binary and service drop-in. The pending
   `90-faceboard-deskintl.conf` is an example for the existing
   `surface-osk.service`: it starts hidden, without --auto, and uses
   350/450 landscape/portrait heights, visual feedback enabled.
6. The controller uses SIGUSR2 to show and SIGUSR1 to hide:
   `systemctl --user kill --kill-whom=main --signal=SIGUSR2 surface-osk.service`.
   Use SIGUSR1 in the same command to hide. The controller must choose
   the currently visible home or external CDP target, not poll a hidden
   page. Import `focusExpression` and `startFocusPolling` from
   `focus.mjs`, enable only in the graphical session, and supply a
   stable target ID (homeId or externalId). Resolve homeSession or the
   active external session, call Runtime.evaluate with that session,
   expression and returnByValue:true, and return only result.value === true.
   Pass the signal handler to run the systemctl command above.
   Polling is guarded, non-overlapping, 400ms by default; show immediately and wait 1000ms before hiding;
   focus returning during that delay cancels the hide. Stop polling when the controller exits.
   Cross-origin iframe focus is conservatively treated as editable when
   its contents cannot be inspected. The helper reads no input value,
   password, text, URL or selection.
7. Verify input focus on home and external tabs, dismissal on blur,
   Japanese conversion, and physical @ / 日英 keys. To roll back,
   stop the keyboard controller polling, restore the saved binary,
   service drop-in and Fcitx files, then reload/restart their user services.

The full controller and real clean-install sequence remain pending.

This keyboard is opt-in for touch devices only. Do not enable the
OSK service, focus polling, or desktop keyboard menu on ThinkPad or
other keyboard-equipped computers by default.

Apply `programming.patch` after `deskintl.patch` at the pinned source.
The simple QWERTY layout stays the default for generic touch installations; the personal tablet can select Code as default in Faceboard settings; **Code** opens a full
coding layout with direct brackets, braces, pipes and quotes plus Ctrl,
Alt, Super, Tab, Esc, arrows and Japanese toggle. **Fn** shows function
and navigation keys; **ABC** returns to the ordinary layout. The service
omits `--no-feedback` so the upstream magnified key preview and press
highlight are enabled. Never print or log typed keys.

Run `bash tests/osk-build.sh` to compile both patches from the pinned
source and verify the installed layer names. The GitHub OSK CI runs it.
