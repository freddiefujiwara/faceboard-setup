#!/usr/bin/env python3
"""Create only new user files for the clean-install Labwc desktop."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "%h/.local/share/faceboard-app/app/node_modules/faceboard-setup"
MANIFEST = ".config/faceboard/desktop-install.json"
MODE = ".config/faceboard/kiosk-mode.json"
UNIT = ".config/systemd/user/faceboard.service"
PREFIX = ".config/systemd/user/"


def user_unit(description, command, after="faceboard.service"):
    restart = "on-failure" if description in ("Faceboard browser mode", "Faceboard normal-mode taskbar") else "no"
    return f"""[Unit]
Description={description}
After={after}
Wants=faceboard.service

[Service]
Type=simple
ExecStart={command}
Restart={restart}
RestartSec=3
"""


def config(home):
    node = next(line.split("=", 1)[1] for line in (ROOT / "common/versions.env").read_text().splitlines()
                if line.startswith("NODE_VERSION="))
    base = (f"ExecStart=%h/.local/bin/mise exec node@{node} -- "
            "%h/.local/share/faceboard-app/app/node_modules/.bin/faceboard serve --port 2525 "
            f"--settings-command {PACKAGE}/common/pending/settings/faceboard-settings"
            " --browser-profile-dir %h/snap/chromium/common/faceboard-kiosk"
            " --browser-profile-dir %h/snap/chromium/common/faceboard-manual")
    original = no_symlink(home, UNIT)
    if original.is_symlink() or not original.is_file() or base not in original.read_text().splitlines():
        raise ValueError("The reviewed common bootstrap service is required.")
    helper = PACKAGE + "/common/desktop/browser.py"
    shell_helper = '$HOME/.local/share/faceboard-app/app/node_modules/faceboard-setup/common/desktop/browser.py'
    taskbar = PACKAGE + "/devices/surface-go2/pending/desktop-taskbar.py"
    dropin = ("[Service]\nEnvironment=FACEBOARD_SETTINGS_KIOSK_READY=1\nExecStart=\n" + base +
              " --display-mode-file %h/.config/faceboard/kiosk-mode.json\n")
    autostart = """#!/bin/sh
[ -n "${WAYLAND_DISPLAY:-}" ] || exit 0
systemctl --user import-environment WAYLAND_DISPLAY
[ -z "${DISPLAY:-}" ] || systemctl --user import-environment DISPLAY
[ -z "${XDG_CURRENT_DESKTOP:-}" ] || systemctl --user import-environment XDG_CURRENT_DESKTOP
[ -n "${XDG_RUNTIME_DIR:-}" ] || exit 0
systemctl --user import-environment XDG_RUNTIME_DIR
FACEBOARD_LABWC_PID=${LABWC_PID:-$PPID}
export FACEBOARD_LABWC_PID
systemctl --user import-environment FACEBOARD_LABWC_PID
systemctl --user restart --no-block faceboard-session-watch.service
"""
    shutdown = """#!/bin/sh
systemctl --user stop --no-block faceboard-session-watch.service faceboard-kiosk.service faceboard-normal-browser.service faceboard-desktop-taskbar.service faceboard-ime.service
"""
    # Fcitx5 must start inside the Labwc session: a D-Bus-activated copy
    # without WAYLAND_DISPLAY cannot serve Wayland text-input and blocks
    # this unit by owning org.fcitx.Fcitx5 first. The user D-Bus service
    # file below routes activation to this unit, session-watch starts it
    # after autostart imported WAYLAND_DISPLAY, and ExecStartPre removes
    # any stale copy that still raced ahead (Restart retries until the
    # D-Bus name is released). No [Install] section: never start it from
    # default.target before the compositor exists.
    ime_unit = """[Unit]
Description=Faceboard Japanese input
After=faceboard.service
Wants=faceboard.service

[Service]
Type=simple
ExecStartPre=-/usr/bin/pkill -x fcitx5
ExecStartPre=/bin/sh -c 'test -S "$XDG_RUNTIME_DIR/${WAYLAND_DISPLAY:-wayland-0}"'
ExecStart=/usr/bin/fcitx5
Restart=on-failure
RestartSec=3
"""
    ime_dbus = """[D-BUS Service]
Name=org.fcitx.Fcitx5
Exec=/usr/bin/systemctl --user start faceboard-ime.service
SystemdService=faceboard-ime.service
"""
    # Labwc Execute uses a shell command, not systemd specifiers.
    menu = f"""<?xml version="1.0"?>
<openbox_menu>
  <menu id="root-menu" label="Faceboard">
    <item label="ホーム"><action name="Execute" command="sh -c '/usr/bin/python3 &quot;{shell_helper}&quot; home'"/></item>
    <item label="ブラウザ"><action name="Execute" command="/usr/bin/snap run chromium"/></item>
    <item label="ターミナル"><action name="Execute" command="foot"/></item>
    <item label="ログアウト"><action name="Exit"/></item>
  </menu>
  <menu id="client-menu" label="ウィンドウ">
    <item label="最大化 / 元に戻す"><action name="ToggleMaximize"/></item>
    <item label="最小化"><action name="Iconify"/></item>
    <item label="閉じる"><action name="Close"/></item>
  </menu>
</openbox_menu>
"""
    rc = """<?xml version="1.0"?>
<labwc_config>
  <core><decoration>server</decoration></core>
  <theme>
    <titlebar><layout>menu:iconify,max,close</layout></titlebar>
    <maximizedDecoration>titlebar</maximizedDecoration>
    <font place="MenuItem"><name>sans</name><size>18</size></font>
    <font place="MenuHeader"><name>sans</name><size>18</size></font>
  </theme>
</labwc_config>
"""
    resources = ROOT / "devices/surface-go2/pending/waybar"
    files = {
        PREFIX + "faceboard.service.d/40-desktop.conf": (dropin, 0o600),
        PREFIX + "faceboard-session-watch.service": (user_unit("Faceboard Labwc session", f"/usr/bin/python3 {PACKAGE}/common/desktop/session-watch.py"), 0o600),
        PREFIX + "faceboard-kiosk.service": (user_unit("Faceboard browser mode", f"/usr/bin/python3 {helper} mode"), 0o600),
        PREFIX + "faceboard-normal-browser.service": (user_unit("Faceboard normal browser", f"/usr/bin/python3 {helper} normal"), 0o600),
        PREFIX + "faceboard-desktop-taskbar.service": (user_unit("Faceboard normal-mode taskbar", f"/usr/bin/python3 {taskbar}"), 0o600),
        PREFIX + "faceboard-ime.service": (ime_unit, 0o600),
        ".local/share/dbus-1/services/org.fcitx.Fcitx5.service": (ime_dbus, 0o600),
        ".config/labwc/autostart": (autostart, 0o700),
        ".config/labwc/shutdown": (shutdown, 0o700),
        ".config/labwc/menu.xml": (menu, 0o600),
        ".config/labwc/rc.xml": (rc, 0o600),
        ".config/labwc/themerc-override": (
            "window.button.width: 44\n"
            "window.button.height: 44\n"
            "window.button.spacing: 6\n"
            "window.titlebar.padding.width: 4\n", 0o600),
        ".config/faceboard/waybar/config.json": ((resources / "config.json").read_text(), 0o600),
        ".config/faceboard/waybar/style.css": ((resources / "style.css").read_text(), 0o600),
    }
    return files


def no_symlink(home, rel):
    path = home
    for part in Path(rel).parts:
        path = path / part
        if path.is_symlink():
            raise ValueError(f"Refusing a symlink: {rel}")
    return path


def preflight(home):
    files = config(home)
    # Never amend an already configured Labwc profile, even if its files
    # do not overlap ours. That migration needs separate review.
    for directory in (".config/labwc", ".config/systemd/user/faceboard.service.d", ".config/faceboard/waybar"):
        p = no_symlink(home, directory)
        if p.exists() and (not p.is_dir() or any(p.iterdir())):
            raise ValueError(f"Existing settings are unchanged: {directory}")
    for rel in [*files, MANIFEST]:
        if no_symlink(home, rel).exists():
            raise ValueError(f"Existing file is unchanged: {rel}")
    mode = no_symlink(home, MODE)
    if mode.exists():
        if not mode.is_file() or type(json.loads(mode.read_text()).get("kiosk")) is not bool:
            raise ValueError("Review the existing kiosk mode.")
    else:
        files[MODE] = ('{"kiosk":true}\n', 0o600)
    return files


def digest(data):
    return hashlib.sha256(data).hexdigest()


def apply(home):
    files = preflight(home)
    manifest = {rel: digest(text.encode()) for rel, (text, _) in files.items()}
    files[MANIFEST] = (json.dumps(manifest, sort_keys=True) + "\n", 0o600)
    # pathlib's recursive mkdir applies mode only to the leaf, not
    # intermediate directories. Create this shared private config parent
    # directly before writing nested files, including with umask 002.
    private = no_symlink(home, ".config/faceboard")
    try:
        private.mkdir(mode=0o700)
    except FileExistsError:
        pass  # Keep an existing directory and its permissions unchanged.
    if not no_symlink(home, ".config/faceboard").is_dir():
        raise ValueError("Existing settings are unchanged: .config/faceboard")
    created = []
    try:
        for rel, (text, mode) in files.items():
            path = no_symlink(home, rel)
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("x") as out:
                created.append(path)
                out.write(text)
            path.chmod(mode)
    except Exception:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise


def rollback(home):
    manifest = no_symlink(home, MANIFEST)
    items = json.loads(manifest.read_text())
    expected = config(home)
    expected[MODE] = ('{"kiosk":true}\n', 0o600)
    if not isinstance(items, dict) or any(rel not in expected or checksum != digest(expected[rel][0].encode()) for rel, checksum in items.items()):
        raise ValueError("Invalid desktop manifest.")
    retained = []
    for rel, checksum in items.items():
        path = no_symlink(home, rel)
        if not path.exists():
            continue
        if path.is_file() and digest(path.read_bytes()) == checksum:
            path.unlink()
        else:
            retained.append(rel)
    if not retained:
        manifest.unlink()
    return retained


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("check", "apply", "rollback"):
        raise SystemExit(2)
    home = Path.home()
    try:
        if sys.argv[1] == "check":
            preflight(home)
        elif sys.argv[1] == "apply":
            apply(home)
        else:
            remaining = rollback(home)
            if remaining:
                print("Edited files kept: " + ", ".join(remaining), file=sys.stderr)
                return 2
    except (OSError, ValueError, TypeError, AttributeError) as error:
        print(str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
