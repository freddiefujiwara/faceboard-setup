#!/usr/bin/env python3
"""Keep desktop units bound to Labwc, including older releases without shutdown."""
import os
from pathlib import Path
import stat
import subprocess
import time

UNITS = ("faceboard-kiosk.service", "faceboard-normal-browser.service",
         "faceboard-desktop-taskbar.service", "faceboard-ime.service")
IME = "faceboard-ime.service"


def socket_identity(path):
    try:
        info = path.stat()
        return (info.st_dev, info.st_ino) if stat.S_ISSOCK(info.st_mode) else None
    except OSError:
        return None


def current_labwc(pid):
    if not pid or not pid.isdecimal():
        return None
    try:
        proc = Path("/proc") / pid
        if proc.joinpath("comm").read_text().strip() != "labwc":
            return None
        return proc.stat().st_ino
    except OSError:
        return None


def ime_available():
    # Japanese input is opt-in per device; only manage the unit where
    # Fcitx5 is actually installed.
    return Path("/usr/bin/fcitx5").is_file()


def main():
    display = os.environ.get("WAYLAND_DISPLAY")
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not display or not runtime:
        raise SystemExit("A Wayland session is required.")
    path = Path(runtime) / display
    original = socket_identity(path)
    if original is None:
        raise SystemExit("Wayland socket is not ready.")
    pid = os.environ.get("FACEBOARD_LABWC_PID")
    proc = current_labwc(pid)
    run = lambda action, *units: subprocess.run(
        ["systemctl", "--user", action, "--no-block", *units], check=True)
    start = ["faceboard-kiosk.service", "faceboard-desktop-taskbar.service"]
    if ime_available():
        # Start after autostart imported WAYLAND_DISPLAY so Fcitx5 can
        # attach to the compositor instead of racing D-Bus activation.
        start.append(IME)
    run("start", *start)
    while socket_identity(path) == original and (proc is None or current_labwc(pid) == proc):
        time.sleep(2)
    run("stop", *UNITS)


if __name__ == "__main__":
    main()
