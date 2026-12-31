"""Select one local voice service. Never return or print a credential."""
import json
import fcntl
from contextlib import contextmanager
import os
from pathlib import Path
import re
import stat
import subprocess

UNITS = {"muse": "faceboard-muse.service", "gemini": "faceboard-gemini.service"}
KEY = re.compile(r"[A-Za-z0-9_-]{1,256}\Z")


def systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, check=False, timeout=8)


def available():
    """Both reviewed services must exist; no commands start while checking."""
    try:
        return all(systemctl("show", unit, "-p", "LoadState", "--value").stdout.strip() == "loaded"
                   for unit in UNITS.values())
    except (OSError, subprocess.SubprocessError):
        return False


def unit_state(unit):
    enabled = systemctl("is-enabled", unit)
    active = systemctl("is-active", unit)
    # Only normal persistent enablement is supported; don't rewrite masked,
    # static, linked or runtime-only service configurations.
    if enabled.stdout.strip() not in ("enabled", "disabled"):
        raise ValueError("unsupported voice service configuration")
    if active.stdout.strip() not in ("active", "inactive", "failed"):
        raise ValueError("voice service is changing")
    return (enabled.stdout.strip() == "enabled", active.stdout.strip() == "active")


def read_key(filename):
    try:
        mode = filename.lstat()
    except FileNotFoundError:
        return ""
    if not stat.S_ISREG(mode.st_mode) or mode.st_mode & 0o077 or mode.st_uid != os.getuid():
        raise ValueError("invalid private key file")
    data = json.loads(filename.read_text())
    if not isinstance(data, dict) or not isinstance(data.get("apiKey"), str) or not KEY.fullmatch(data["apiKey"]):
        raise ValueError("invalid private key file")
    return data["apiKey"]


def state(filename):
    states = {name: unit_state(unit) for name, unit in UNITS.items()}
    # The selection reflects what actually runs, not a stale preference.
    return {"provider": "gemini" if states["gemini"][1] or states["gemini"][0] else "muse",
            "keyConfigured": bool(read_key(filename))}


def checked(*args):
    if systemctl(*args).returncode:
        raise RuntimeError("voice service switch failed")


@contextmanager
def provider_lock(filename):
    # Same lock for settings transitions and voice-package updates. Never
    # change service selection while the reviewed package directory is swapped.
    parent = filename.parent
    if any(p.is_symlink() for p in (parent, *parent.parents)):
        raise ValueError("Unsafe voice configuration path")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(parent / ".gemini-voice.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Unsafe voice lock")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("Voice package update or switch in progress") from error
        yield


def switch(request, filename, write_config):
    with provider_lock(filename):
        return switch_locked(request, filename, write_config)


def switch_locked(request, filename, write_config):
    provider, key = request.get("provider"), request.get("apiKey")
    if provider not in UNITS or not isinstance(key, str) or (key and not KEY.fullmatch(key)) or (provider == "muse" and key):
        raise ValueError("invalid voice selection")
    previous_key = read_key(filename)
    if provider == "gemini" and not (key or previous_key):
        raise ValueError("Gemini key required")
    previous = {name: unit_state(unit) for name, unit in UNITS.items()}
    other = "muse" if provider == "gemini" else "gemini"
    target_changed = previous[provider] != (True, True) or previous[other] != (False, False)
    key_changed = bool(key and key != previous_key)
    if not target_changed and not key_changed:
        return state(filename)
    try:
        if key_changed:
            write_config(filename, {"apiKey": key})
        # Stop the other process before starting the new one. A call cannot
        # have two microphone owners. Disabling the other persists the choice.
        if previous[other][1]:
            checked("stop", UNITS[other])
        if previous[other][0]:
            checked("disable", UNITS[other])
        if not previous[provider][0]:
            checked("enable", UNITS[provider])
        if not previous[provider][1]:
            checked("start", UNITS[provider])
        elif key_changed:
            checked("restart", UNITS[provider])
        if unit_state(UNITS[provider]) != (True, True) or unit_state(UNITS[other]) != (False, False):
            raise RuntimeError("voice service switch failed")
    except Exception:
        # No automatic fallback to a second AI when a conversation fails;
        # rollback only a failed local service transition.
        if key_changed:
            if previous_key:
                write_config(filename, {"apiKey": previous_key})
            else:
                filename.unlink(missing_ok=True)
        for name in UNITS:
            unit = UNITS[name]
            systemctl("stop", unit)
            systemctl("enable" if previous[name][0] else "disable", unit)
        for name in UNITS:
            if previous[name][1]:
                systemctl("start", UNITS[name])
        raise
    return state(filename)
