#!/usr/bin/env python3
"""Read-only Surface kiosk health report. No service starts, configuration writes,
browser profile reads, or voice calls. Optional probes never print raw output."""
import argparse
import ast
import json
import os
from pathlib import Path
import re
import subprocess
import time
from http.client import HTTPConnection
import pwd


def run(*args, timeout=3):
    try:
        result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, timeout=timeout, check=False)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def health():
    try:
        connection = HTTPConnection("127.0.0.1", 2525, timeout=2)
        try:
            connection.request("GET", "/health")
            response = connection.getresponse()
            return response.status == 200 and json.loads(response.read(1024)).get("ok") is True
        finally:
            connection.close()
    except (OSError, ValueError, AttributeError):
        return False


def package_version(name, home):
    # Only read known package manifest versions, never runtime config.
    try:
        data = json.loads((home / "faceboard/node_modules" / name / "package.json").read_text())
        value = data.get("version", "")
        return value if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value) else None
    except (OSError, ValueError, AttributeError):
        return None


def volume_level(output):
    match = re.fullmatch(r"Volume:\s+([0-9]+(?:\.[0-9]+)?)(?:\s+(\[MUTED\]))?", output or "")
    if not match:
        return None
    level = float(match[1])
    if not 0 <= level < 100:
        return None
    return int(level * 100 + 0.5), bool(match[2])


def ready_times(output):
    values = {}
    for line in (output or "").splitlines():
        match = re.fullmatch(r"(BROWSER_READY_MS|HOME_READY_MS)(?:=|[ \t]+)([0-9]{1,7})", line.strip())
        if match:
            values[match[1]] = int(match[2])
    return values


def cap_status(text):
    # Static hint only; never execute or print a handler's source.
    # Parse literal argv arrays in Python source, including absolute wpctl paths.
    text = text or ""
    matches = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        tree = None
    if tree is not None:
        for node in ast.walk(tree):
            if not isinstance(node, (ast.List, ast.Tuple)):
                continue
            args = [element.value if isinstance(element, ast.Constant)
                    and isinstance(element.value, str) else None for element in node.elts]
            if len(args) < 3 or Path(args[0] or "").name != "wpctl" or args[1] != "set-volume":
                continue
            for i, arg in enumerate(args[:-1]):
                if arg in ("-l", "--limit"):
                    matches.append(args[i+1])
    else:
        # Shell snippets must name wpctl set-volume before the cap option.
        matches = re.findall(r"(?:^|\s)(?:/[^\s]+/)?wpctl\s+set-volume[^\n;]*?\s(?:-l|--limit)\s+['\"]?([12]\.0)(?:['\"]|\s|$)", text)
    # Also accept a literal argument fragment for callers inspecting only options.
    if not matches:
        fragment = re.fullmatch(r"\s*\[['\"](?:-l|--limit)['\"],\s*['\"]([12]\.0)['\"]\]\s*", text)
        if fragment:
            matches = [fragment[1]]
    return "200%" if matches and set(matches) == {"2.0"} else "100%" if matches and set(matches) == {"1.0"} else None


def own_graphical_session(probe, uid):
    # List only session identifiers and numeric UIDs; never print raw output.
    for line in (probe("loginctl", "list-sessions", "--no-legend", "--no-pager") or "").splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[1] != str(uid) or not re.fullmatch(r"[A-Za-z0-9_-]+", fields[0]):
            continue
        session = fields[0]
        props = {key: probe("loginctl", "show-session", session, "--property=" + key, "--value")
                 for key in ("User", "Seat", "Remote", "Active", "Type", "LockedHint", "Service", "Class", "State")}
        if (props["User"] == str(uid) and props["Seat"] == "seat0" and props["Remote"] == "no"
            and props["Active"] == "yes" and props["Type"] in ("wayland", "x11")
            and props["Class"] == "user" and props["State"] == "active"):
            if props["LockedHint"] == "no" and props["Service"] == "gdm-autologin":
                return "active unlocked autologin session"
            return "active graphical session; not verified as unlocked autologin"
    return None


def audit(probe=run, health_probe=health, home=None, volume_hook=None,
          gdm_config=Path("/etc/gdm3/custom.conf"), boot_marker=None):
    home = home or Path.home()
    rows = []
    def add(label, status, detail=""):
        rows.append((label, status, detail))
    for unit in ("faceboard.service", "faceboard-muse.service", "faceboard-kiosk.service",
                 "surface-osk.service", "xdg-desktop-portal.service"):
        active = probe("systemctl", "--user", "is-active", unit) == "active"
        add(unit, "PASS" if active else "WARN", "active" if active else "not active or unavailable")
    add("Faceboard local health", "PASS" if health_probe() else "FAIL")
    for command, args, pattern in (
        ("Node", ("mise", "exec", "--", "node", "--version"), r"v\d+\.\d+\.\d+"),
        ("Python", ("mise", "exec", "--", "python", "--version"), r"Python \d+\.\d+\.\d+"),
    ):
        value = probe(*args)
        add(command, "PASS" if value and re.fullmatch(pattern, value) else "WARN",
            value if value and re.fullmatch(pattern, value) else "unavailable")
    for name in ("faceboard", "faceboard-ui", "faceboard-muse"):
        version = package_version(name, home)
        add(name + " manifest", "PASS" if version else "WARN", version or "not in standard install path")
    if probe("systemctl", "--user", "is-active", "xdg-desktop-portal.service") == "active":
        start = time.monotonic()
        value = probe("gdbus", "call", "--session", "--dest", "org.freedesktop.portal.Desktop",
                      "--object-path", "/org/freedesktop/portal/desktop", "--method",
                      "org.freedesktop.portal.Settings.Read", "org.freedesktop.appearance", "color-scheme")
        elapsed = time.monotonic() - start
        add("Portal Settings.Read", "PASS" if value and elapsed < 2 else "WARN",
            f"{elapsed:.3f}s" if value else "unavailable")
    else:
        add("Portal Settings.Read", "WARN", "skipped because portal is not active")
    ready = ready_times(probe("journalctl", "--user", "-b", "-u", "faceboard-kiosk.service",
                             "-n", "200", "--no-pager", "-o", "cat",
                             "--grep=^(BROWSER_READY_MS|HOME_READY_MS)(=|[[:space:]]+)[0-9]+$"))
    for field in ("BROWSER_READY_MS", "HOME_READY_MS"):
        value = ready.get(field)
        add(field, "PASS" if value is not None else "WARN",
            str(value) if value is not None else "no matching timing record")
    volume = volume_level(probe("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"))
    add("Current volume", "PASS" if volume is not None else "WARN",
        f"{volume[0]}%" + (" muted" if volume[1] else "") if volume else "unavailable")
    cap = None
    volume_hook = volume_hook or home / ".local/bin/faceboard-volume-wake.py"
    try:
        cap = cap_status(volume_hook.read_text())
    except OSError:
        pass
    add("Volume cap static hint", "PASS" if cap == "200%" else "WARN", cap or "not verified")
    # Match only enable flag; do not output autologin username.
    try:
        conf = gdm_config.read_text()
        enabled = bool(re.search(r"^\s*AutomaticLoginEnable\s*=\s*true\s*$", conf, re.M | re.I))
        matches = re.findall(r"^\s*AutomaticLogin\s*=\s*([^\s#]+)\s*$", conf, re.M)
        own_account = matches == [pwd.getpwuid(os.getuid()).pw_name]
    except (OSError, KeyError):
        enabled = own_account = False
    add("GDM autologin enable setting", "PASS" if enabled else "WARN",
        "enabled" if enabled else "not verified")
    add("GDM autologin current owner", "PASS" if enabled and own_account else "WARN",
        "matches current user" if enabled and own_account else "not verified")
    session = os.environ.get("XDG_SESSION_ID", "")
    if re.fullmatch(r"[A-Za-z0-9_-]+", session):
        props = {key: probe("loginctl", "show-session", session, "--property=" + key, "--value")
                 for key in ("User", "Service", "Seat", "Remote", "LockedHint")}
        eligible = props == {"User":str(os.getuid()), "Service":"gdm-autologin",
                             "Seat":"seat0", "Remote":"no", "LockedHint":"no"}
        add("Current session eligibility", "PASS" if eligible else "WARN",
            "local unlocked autologin" if eligible else "not eligible or unavailable")
    else:
        add("Current session eligibility", "WARN", "no current session identifier")
    graphical = own_graphical_session(probe, os.getuid())
    add("Own graphical session", "PASS" if graphical else "WARN", graphical or "not verified")
    marker = boot_marker or Path(f"/run/user/{os.getuid()}/faceboard-boot-session-restored")
    add("Boot restoration marker", "PASS" if marker.is_dir() else "WARN",
        "present" if marker.is_dir() else "absent; may be expected after manual login")
    ime = probe("fcitx5-remote")
    ime_service = probe("systemctl", "--user", "is-active", "faceboard-ime.service") == "active"
    add("Fcitx5 service", "PASS" if ime_service else "WARN",
        "active" if ime_service else "not active or unavailable")
    registered = probe("busctl", "--user", "call", "org.freedesktop.DBus",
                       "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                       "s", "org.fcitx.Fcitx5") == "b true"
    add("Fcitx5 D-Bus name", "PASS" if registered else "WARN",
        "registered" if registered else "not verified")
    input_known = ime in ("1", "2") or (ime == "0" and registered)
    add("Fcitx5 input method", "PASS" if input_known else "WARN",
        {"0":"no active input context; Japanese conversion not checked",
         "1":"inactive input method", "2":"active input method"}.get(
            ime, "service registered; input state unavailable in this session" if registered else
            "service active; input state unavailable in this session" if ime_service else "not available"))
    return rows


def exit_code(rows):
    return 1 if any(status == "FAIL" for _, status, _ in rows) else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--surface-go2", action="store_true", required=True)
    parser.add_argument("--volume-hook", type=Path, help="Optional volume handler source (default ~/.local/bin/faceboard-volume-wake.py); static check only.")
    args = parser.parse_args()
    rows = audit(volume_hook=args.volume_hook)
    for name, status, detail in rows:
        print(f"{status} {name}: {detail}")
    return exit_code(rows)


if __name__ == "__main__":
    raise SystemExit(main())
