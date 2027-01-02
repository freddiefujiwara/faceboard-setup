#!/usr/bin/env python3
"""Launch the dedicated Faceboard browser in a local Labwc session."""
import json
import os
from pathlib import Path
import subprocess
import sys


def kiosk_mode(path):
    try:
        return json.loads(path.read_text()).get("kiosk") is not False
    except (OSError, ValueError, AttributeError):
        return True


def command(home, kiosk):
    name = "faceboard-kiosk" if kiosk else "faceboard-normal"
    # Chromium Snap can access its own common directory, not arbitrary
    # hidden home directories. Never reuse the user's regular browser profile.
    profile = home / "snap/chromium/common" / name
    flags = ["--kiosk", "--disable-overscroll-history-navigation"] if kiosk else ["--new-window"]
    return ["/usr/bin/snap", "run", "chromium", "--remote-debugging-port=0", "--ozone-platform=wayland",
            "--no-first-run", "--no-default-browser-check",
            "--user-data-dir=" + str(profile), *flags, "http://127.0.0.1:2525/"]


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("mode", "normal", "home"):
        raise SystemExit(2)
    home = Path.home()
    kiosk = kiosk_mode(home / ".config/faceboard/kiosk-mode.json")
    if sys.argv[1] == "home":
        unit = "faceboard-kiosk.service" if kiosk else "faceboard-normal-browser.service"
        subprocess.run(["systemctl", "--user", "start", "--no-block", unit], check=True)
        return
    if not os.environ.get("WAYLAND_DISPLAY"):
        raise SystemExit("A local Wayland session is required.")
    if sys.argv[1] == "mode" and not kiosk:
        # Normal browser belongs to its own service. Switching back to kiosk
        # does not terminate that browser or ordinary Chromium windows.
        subprocess.run(["systemctl", "--user", "start", "--no-block",
                        "faceboard-normal-browser.service"], check=True)
        os.execl("/usr/bin/sleep", "sleep", "infinity")
        return
    args = command(home, sys.argv[1] == "mode")
    profile = Path(next(x.split("=", 1)[1] for x in args if x.startswith("--user-data-dir=")))
    if profile.is_symlink():
        raise SystemExit("Refusing a symlinked browser profile.")
    os.execv(args[0], args)


if __name__ == "__main__":
    main()
