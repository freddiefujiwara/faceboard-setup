"""Read-only update inventory; no sudo, installs, or package index refresh."""
import concurrent.futures
import datetime
import json
import os
import platform
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path

PACKAGES = ("faceboard", "faceboard-ui", "faceboard-muse", "faceboard-setup", "board-json", "board-json-ui")
VOICE_PACKAGE = "faceboard-gemini"
APT_PACKAGES = ("labwc", "waybar")
ENV = {**os.environ, "LC_ALL": "C", "LANG": "C"}
VERSION = re.compile(r"^[0-9][0-9A-Za-z.+:~_-]{0,79}$")


def version(value):
    return value if isinstance(value, str) and VERSION.fullmatch(value) else None


def command(args, timeout=8):
    # User systemd services often do not have ~/.local/bin on PATH even
    # when their ExecStart uses the absolute mise launcher.
    if args[0] == "mise":
        fallback = Path.home() / ".local/bin/mise"
        executable = shutil.which("mise") or (str(fallback) if fallback.is_file() and os.access(fallback, os.X_OK) else "mise")
        args = [executable, *args[1:]]
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, env=ENV, text=True,
                                timeout=timeout, check=False)
        return result.stdout if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return None


def metadata(path, name):
    try:
        value = json.loads(path.read_text())
        return version(value.get("version")) if value.get("name") == name else None
    except (OSError, ValueError, AttributeError):
        return None


def installed_package(name, root):
    if name == "faceboard-setup":
        return metadata(Path(__file__).resolve().parents[3] / "package.json", name)
    if name == VOICE_PACKAGE:
        return metadata(Path.home() / ".local/share/faceboard-voice/node_modules" / name / "package.json", name)
    if root is None:
        return None
    candidates = [root / "node_modules" / name / "package.json"]
    if name == "faceboard":
        candidates.insert(0, root / "package.json")
    if root.parent.name == "node_modules":
        candidates.append(root.parent / name / "package.json")
    for candidate in candidates:
        found = metadata(candidate, name)
        if found is not None:
            return found
    return None


def npm_latest(name):
    if name not in (*PACKAGES, VOICE_PACKAGE):
        return None
    try:
        req = urllib.request.Request("https://registry.npmjs.org/" + name + "/latest",
                                     headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=6) as response:
            data = response.read(262145)
        if len(data) > 262144:
            return None
        value = json.loads(data)
        return version(value.get("version")) if value.get("name") == name else None
    except (OSError, ValueError, AttributeError):
        return None


def mise_release():
    try:
        request = urllib.request.Request("https://api.github.com/repos/jdx/mise/releases/latest",
                                         headers={"Accept": "application/vnd.github+json", "User-Agent": "Faceboard"})
        with urllib.request.urlopen(request, timeout=6) as response:
            data = response.read(262145)
        if len(data) > 262144:
            return None
        tag = json.loads(data).get("tag_name")
        return version(tag.removeprefix("v")) if isinstance(tag, str) else None
    except (OSError, ValueError, AttributeError):
        return None


def mise_current(tool):
    raw = command(["mise", "current", tool], timeout=3)
    return version(raw.strip()) if raw else None


def mise_latest(tool, current):
    # Stay within the installed Node major / Python major.minor line.
    if current is None:
        return None
    pieces = current.split(".")
    if len(pieces) < 3 or not all(part.isdigit() for part in pieces[:2]):
        return None
    series = pieces[0] if tool == "node" else ".".join(pieces[:2])
    raw = command(["mise", "latest", tool + "@" + series], timeout=10)
    return version(raw.strip()) if raw else None


def apt_policy(name):
    output = command(["apt-cache", "policy", name], timeout=3)
    if output is None:
        return None, None
    values = {}
    for line in output.splitlines():
        key, sep, value = line.strip().partition(":")
        if sep and key in ("Installed", "Candidate"):
            values[key] = version(value.strip())
    return values.get("Installed"), values.get("Candidate")


def snap_version(output, name):
    if not output:
        return None
    for line in output.splitlines():
        columns = line.split()
        if len(columns) >= 2 and columns[0] == name:
            return version(columns[1])
    return None


def chromium_row():
    current = snap_version(command(["snap", "list", "chromium"], timeout=3), "chromium")
    if current:
        listing = command(["snap", "refresh", "--list"], timeout=6)
        candidate = snap_version(listing, "chromium")
        if candidate is None and listing and (listing.startswith("Name ") or "All snaps up to date" in listing):
            candidate = current
        return row("Chromium (Snap)", current, candidate, "Snap")
    for name in ("chromium", "chromium-browser"):
        installed, candidate = apt_policy(name)
        if installed is not None:
            return row("Chromium (APT)", installed, candidate, "APT cache")
    return row("Chromium", None, None, "APT/Snap")


def apt_count():
    raw = command(["apt", "list", "--upgradable"], timeout=3)
    if raw is None:
        return None
    return sum("[upgradable from:" in line for line in raw.splitlines())


def row(name, current, candidate, source):
    return {"name": name, "current": current, "candidate": candidate, "source": source}


def collect():
    app = os.environ.get("FACEBOARD_APP_ROOT")
    root = Path(app) if app and Path(app).is_absolute() else None
    packages = [(name, installed_package(name, root)) for name in PACKAGES]
    voice = installed_package(VOICE_PACKAGE, root)
    if voice:
        packages.append((VOICE_PACKAGE, voice))
    tools = [(name, mise_current(name)) for name in ("node", "python")]
    # All network lookups only happen when the user presses Check. They are
    # bounded and independent: a failed lookup stays unknown, not up to date.
    with concurrent.futures.ThreadPoolExecutor(max_workers=9) as pool:
        mise_release_job = pool.submit(mise_release)
        npm_jobs = [(name, current, pool.submit(npm_latest, name) if current else None)
                    for name, current in packages]
        mise_jobs = [(name, current, pool.submit(mise_latest, name, current))
                     for name, current in tools]
        user = [row(name, current, job.result() if job else None, "npm")
                for name, current, job in npm_jobs]
        user.extend(row("Node.js" if name == "node" else "Python", current, job.result(), "mise")
                    for name, current, job in mise_jobs)
        latest_mise = mise_release_job.result()
    raw = command(["mise", "--version"], timeout=3)
    mise_version = version(raw.split()[0]) if raw and raw.split() else None
    user.append(row("mise", mise_version, latest_mise, "mise"))
    admin = [row(name, *apt_policy(name), "APT cache") for name in APT_PACKAGES]
    admin.append(chromium_row())
    try:
        os_version = version(platform.freedesktop_os_release().get("VERSION_ID"))
    except OSError:
        os_version = None
    admin.append(row("OS", os_version, None, "OS"))
    sdk = command(["/opt/musegadget/venv/bin/python", "-I", "-c",
                   "from importlib.metadata import version; print(version('musegadget'))"], timeout=3)
    admin.append(row("Muse SDK", version(sdk.strip()) if sdk else None, None, "SDK"))
    return {"ok": True, "updates": {"checkedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "user": user, "admin": admin, "aptCount": apt_count()}}
