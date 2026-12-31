"""User-only managed Faceboard npm updates. Stage, verify, switch, roll back."""
import ctypes
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.request
from pathlib import Path

import update_inventory as inventory

STABLE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")
PACKAGES = inventory.PACKAGES
VOICE_PACKAGE = inventory.VOICE_PACKAGE
VOICE_UNIT = 'faceboard-gemini.service'
MUSE_UNIT = 'faceboard-muse.service'
UNIT = "faceboard.service"
JOB = "faceboard-update"
HOME = Path.home()
VOICE = HOME / '.local/share/faceboard-voice'
VOICE_KEY = HOME / '.config/faceboard/gemini-key.json'
APP = HOME / ".local/share/faceboard-app/app"
STATE = HOME / ".local/state/faceboard/update.json"
LOCK = STATE.with_suffix(".lock")
MISE = HOME / ".local/bin/mise"
NODE_OVERRIDE = HOME / ".config/systemd/user/faceboard.service.d/zz-faceboard-node.conf"
NODE_NAME = "Node.js"
MISE_NAME = "mise"
PYTHON_NAME = "Python"
PYTHON_CONFIG = HOME / ".config/mise/config.toml"


def numeric(value):
    return tuple(map(int, value.split("."))) if isinstance(value, str) and STABLE.fullmatch(value) else None


def newer(current, candidate):
    a, b = numeric(current), numeric(candidate)
    return a is not None and b is not None and a < b and a[0] == b[0]


def mise_version(exe=MISE):
    return numeric(command([exe, "--version"]).split()[0])


def mise_newer(current, candidate):
    a, b = numeric(current), numeric(candidate)
    return a is not None and b is not None and a < b


def python_newer(current, candidate):
    a, b = numeric(current), numeric(candidate)
    return a is not None and b is not None and a < b and a[:2] == b[:2]


def python_config():
    if (not no_links(PYTHON_CONFIG) or not PYTHON_CONFIG.is_file() or
            os.environ.get("XDG_CONFIG_HOME", str(HOME / ".config")) != str(HOME / ".config") or
            any(PYTHON_CONFIG.parent.glob("*.lock"))):
        raise ValueError("Python is not an exact unmanaged global pin")
    raw = PYTHON_CONFIG.read_text()
    data = tomllib.loads(raw)
    current = data.get("tools", {}).get("python")
    if numeric(current) is None or inventory.mise_current("python") != current:
        raise ValueError("Python pin not active")
    # Replace only a simple unique Python entry in [tools]. Leave all other
    # settings, comments and user-defined environments untouched.
    matches = list(re.finditer(r'(?m)^([ \t]*python[ \t]*=[ \t]*")(\d+\.\d+\.\d+)("[ \t]*(?:#.*)?$)',raw))
    if len(matches) != 1 or matches[0].group(2) != current:
        raise ValueError("Python pin is not a simple exact entry")
    return current, raw, matches[0].span(2)


def python_text(current, raw, span, target):
    updated = raw[:span[0]] + target + raw[span[1]:]
    data = tomllib.loads(raw)
    data["tools"]["python"] = target
    if tomllib.loads(updated) != data:
        raise ValueError("Unexpected Python config change")
    return updated


def install_python(candidate, mise):
    command([mise, "install", "python@" + candidate], timeout=180, cwd=APP)
    actual = command([mise,"exec","python@" + candidate,"--","python","-c",
                      'import sys,ssl; print(".".join(map(str,sys.version_info[:3])))'],cwd=APP)
    if actual != candidate:
        raise ValueError("Python verification failed")


def no_links(path):
    return not any(p.is_symlink() for p in (path, *path.parents))


def supported():
    root = os.environ.get("FACEBOARD_APP_ROOT")
    return (os.getuid() != 0 and root is not None and
            Path(root).resolve() == APP / "node_modules/faceboard" and
            no_links(APP) and APP.is_dir() and no_links(STATE) and no_links(LOCK) and
            MISE.is_file() and no_links(MISE) and MISE.stat().st_uid == os.getuid() and os.access(MISE, os.X_OK) and
            shutil.which("systemd-run") is not None and shutil.which("systemctl") is not None)


def installed():
    data = json.loads((APP / "package.json").read_text())
    deps = data.get("dependencies", {})
    if (not isinstance(deps, dict) or not deps or set(deps) - set(PACKAGES) or
            data.get("scripts") or data.get("devDependencies") or data.get("workspaces") or
            not {"faceboard", "faceboard-setup"} <= set(deps)):
        raise ValueError("Unmanaged dependencies")
    versions = {name: inventory.metadata(APP / "node_modules" / name / "package.json", name)
                for name in deps}
    if any(numeric(value) is None for value in versions.values()):
        raise ValueError("Invalid installed package")
    return versions


def voice_installed():
    if not VOICE.is_dir() or not no_links(VOICE) or not no_links(VOICE / 'package.json'):
        raise ValueError("Unmanaged voice installation")
    data = json.loads((VOICE / 'package.json').read_text())
    deps = data.get('dependencies')
    if not isinstance(deps, dict) or set(deps) != {VOICE_PACKAGE} or data.get('scripts') or data.get('devDependencies') or data.get('workspaces'):
        raise ValueError("Unmanaged voice dependencies")
    metadata = VOICE / 'node_modules' / VOICE_PACKAGE / 'package.json'
    if not no_links(metadata) or not metadata.is_file() or metadata.stat().st_uid != os.getuid():
        raise ValueError('Unmanaged voice package metadata')
    version = inventory.metadata(metadata, VOICE_PACKAGE)
    if numeric(version) is None:
        raise ValueError("Voice package unavailable")
    return version


def voice_ready():
    # Do not read the key, change selection, or restart either voice service.
    if os.environ.get('XDG_CONFIG_HOME', str(HOME / '.config')) != str(HOME / '.config'):
        return False
    try:
        voice_installed()
        def prop(unit, name):
            return command(['systemctl', '--user', 'show', unit, '-p', name, '--value'], timeout=3)
        unit = command(['systemctl', '--user', 'cat', VOICE_UNIT], timeout=3)
        effective = []
        for line in unit.splitlines():
            if line.startswith('ExecStart='):
                arg = line.removeprefix('ExecStart=')
                if not arg: effective.clear()
                else: effective.append(arg)
        expected = '%h/.local/bin/mise exec -- node %h/.local/share/faceboard-voice/node_modules/faceboard-gemini/bin/faceboard-gemini.js'
        return (effective == [expected] and prop(VOICE_UNIT, 'LoadState') == 'loaded'
                and prop(VOICE_UNIT, 'ActiveState') == 'inactive'
                and prop(VOICE_UNIT, 'UnitFileState') == 'disabled'
                and prop(MUSE_UNIT, 'ActiveState') == 'active')
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return False


def available(rows):
    try:
        versions = installed() if supported() else {}
    except (OSError, ValueError, TypeError):
        return []
    result = [r["name"] for r in rows if r["name"] in versions and
              versions[r["name"]] == r["current"] and newer(r["current"], r["candidate"])]
    if versions and any(r['name'] == VOICE_PACKAGE for r in rows):
        try:
            current = voice_installed()
            result.extend(VOICE_PACKAGE for r in rows if r['name'] == VOICE_PACKAGE
                          and r['current'] == current and newer(current, r['candidate'])
                          and voice_ready() and idle_call())
        except (OSError, ValueError, TypeError, subprocess.SubprocessError):
            pass
    if versions:
        try:
            old, _ = node_command()
            result.extend(NODE_NAME for r in rows if r["name"] == NODE_NAME and
                          r["current"] == old and newer(old, r["candidate"]))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    if versions:
        try:
            version = mise_version(MISE)
            result.extend(MISE_NAME for r in rows if r["name"] == MISE_NAME and
                          numeric(r["current"]) == version and mise_newer(r["current"], r["candidate"]))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    if versions:
        try:
            python, _, _ = python_config()
            result.extend(PYTHON_NAME for r in rows if r["name"] == PYTHON_NAME and
                          r["current"] == python and python_newer(python,r["candidate"]))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return result


def write_state(status):
    STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=STATE.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump({"status": status}, f)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, STATE)
        finally:
            tmp.unlink(missing_ok=True)


def status():
    try:
        value = json.loads(STATE.read_text()).get("status")
        if value == "running":
            try:
                if command(["systemctl", "--user", "is-active", JOB + ".service"], timeout=3) != "active":
                    return "failed"
            except (OSError, subprocess.SubprocessError):
                return "failed"
        return value if value in ("running", "complete", "failed") else "idle"
    except (OSError, ValueError, AttributeError):
        return "idle"


def command(args, timeout=30, cwd=None):
    # No shell, no sudo, no user-supplied executable or arguments.
    result = subprocess.run([str(a) for a in args], cwd=cwd,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=timeout, check=True, text=True)
    return result.stdout.strip()


def active():
    return command(["systemctl", "--user", "is-active", UNIT], timeout=5) == "active"


def request(path):
    with urllib.request.urlopen("http://127.0.0.1:2525/" + path, timeout=3) as response:
        return json.loads(response.read(65536))


def idle_call():
    return not any(b.get("id") == "microphone" and b.get("label") == "×"
                   for b in request("overlay").get("buttons", []))


def healthy():
    for _ in range(20):
        try:
            if active() and request("health").get("ok") is True:
                return True
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        time.sleep(1)
    return False


def exchange(a, b):
    # Atomic Linux rename exchange keeps both complete directories on disk.
    libc = ctypes.CDLL(None, use_errno=True)
    rc = libc.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2)
    if rc != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def running_node():
    pid = command(["systemctl", "--user", "show", UNIT, "-p", "MainPID", "--value"])
    if not pid.isdigit() or int(pid) <= 1:
        raise ValueError("No running Faceboard")
    path = Path("/proc") / pid / "exe"
    exe = path.resolve(strict=True)
    if exe.name != "node":
        raise ValueError("Expected Node")
    version = command([exe, "-p", "process.versions.node"])
    if numeric(version) is None or numeric(version)[0] < 24:
        raise ValueError("Unexpected Node version")
    return version



def node_command():
    """Only manage the exact Faceboard unit created by our installer."""
    if not no_links(NODE_OVERRIDE):
        raise ValueError("Unmanaged override")
    unit = command(["systemctl", "--user", "cat", UNIT])
    effective = []
    for line in unit.splitlines():
        if line.startswith("ExecStart="):
            arg = line.removeprefix("ExecStart=")
            if not arg:
                effective.clear()
            else:
                effective.append(arg)
    if len(effective) != 1:
        raise ValueError("Unmanaged start command")
    pattern = (r"%h/\.local/bin/mise exec node@(24\.\d+\.\d+) -- "
               r"%h/\.local/share/faceboard-app/app/node_modules/\.bin/faceboard serve --port 2525 "
               r"--settings-command %h/\.local/share/faceboard-app/app/node_modules/faceboard-setup/common/pending/settings/faceboard-settings"
               r"(?: --display-mode-file %h/\.config/faceboard/kiosk-mode\.json)?")
    match = re.fullmatch(pattern, effective[0])
    if not match:
        raise ValueError("Unmanaged start command")
    old = match.group(1)
    if old != running_node():
        raise ValueError("Node pin does not match the running process")
    if NODE_OVERRIDE.exists() and NODE_OVERRIDE.read_text() != "[Service]\nExecStart=\nExecStart=" + effective[0] + "\n":
        raise ValueError("Unmanaged override")
    return old, effective[0]


def atomic_text(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(value)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def install_node(candidate, mise=None):
    mise = mise or MISE
    command([mise, "install", "node@" + candidate], timeout=180, cwd=APP)
    if command([mise, "exec", "node@" + candidate, "--", "node", "-p",
                "process.versions.node"], cwd=APP) != candidate:
        raise ValueError("Node verification failed")


def stage_install(stage, versions, node, mise=None):
    mise = mise or MISE
    # All direct versions are exact and resolved from trusted npm registry.
    # Never reuse package scripts nor an absolute tarball from bootstrap.
    command([mise, "exec", "node@" + node, "--", "npm", "install",
             "--prefix", stage, "--save-exact", "--omit=dev", "--ignore-scripts",
             "--no-audit", "--no-fund", "--registry=https://registry.npmjs.org",
             *[name + "@" + version for name, version in versions.items()]],
            timeout=240, cwd=stage)
    for name, version in versions.items():
        if inventory.metadata(stage / "node_modules" / name / "package.json", name) != version:
            raise ValueError("Version verification failed")
    helper = stage / "node_modules/faceboard-setup/common/pending/settings/faceboard-settings"
    if not helper.is_file() or not os.access(helper, os.X_OK):
        raise ValueError("Missing settings helper")
    command([mise, "exec", "node@" + node, "--", stage / "node_modules/.bin/faceboard", "--help"],
            timeout=15, cwd=stage)


def stage_voice(stage, version, node, mise=None):
    mise = mise or MISE
    command([mise, 'exec', 'node@' + node, '--', 'npm', 'install', '--prefix', stage,
             '--save-exact', '--omit=dev', '--ignore-scripts', '--no-audit', '--no-fund',
             '--registry=https://registry.npmjs.org', VOICE_PACKAGE + '@' + version], timeout=240, cwd=stage)
    package = stage / 'node_modules' / VOICE_PACKAGE
    if inventory.metadata(package / 'package.json', VOICE_PACKAGE) != version:
        raise ValueError('Voice version verification failed')
    exe = package / 'bin/faceboard-gemini.js'
    if not exe.is_file() or not os.access(exe, os.X_OK):
        raise ValueError('Missing voice entry point')
    command([mise, 'exec', 'node@' + node, '--', 'node', '--check', exe], timeout=15, cwd=stage)


def update(checked):
    if VOICE_PACKAGE in checked:
        import voice_provider
        with voice_provider.provider_lock(VOICE_KEY):
            return update_locked(checked)
    return update_locked(checked)


def update_locked(checked):
    if not supported() or not active() or not idle_call():
        raise ValueError("Managed idle Faceboard is required")
    current = installed()
    voice_change = VOICE_PACKAGE in checked
    voice_current = None
    if voice_change:
        voice_current = voice_installed()
        if not voice_ready() or not newer(voice_current, checked[VOICE_PACKAGE]) or inventory.npm_latest(VOICE_PACKAGE) != checked[VOICE_PACKAGE]:
            raise ValueError('Select Muse before the voice package update')
    targets = dict(current)
    node = running_node()
    target_node = checked.get(NODE_NAME, node)
    node_change = NODE_NAME in checked
    mise_change = MISE_NAME in checked
    python_change = PYTHON_NAME in checked
    python_written = False
    if python_change:
        python, python_raw, python_span = python_config()
        target_python = checked[PYTHON_NAME]
        if not python_newer(python,target_python) or inventory.mise_latest("python",python) != target_python:
            raise ValueError("Python candidate changed")
    mise_stage = None
    mise_swapped = False
    if mise_change:
        current_mise = ".".join(map(str, mise_version(MISE)))
        if not mise_newer(current_mise, checked[MISE_NAME]) or inventory.mise_release() != checked[MISE_NAME]:
            raise ValueError("mise candidate changed")
    old_override = None
    effective = None
    if node_change:
        old, effective = node_command()
        if not newer(old, target_node) or inventory.mise_latest("node", old) != target_node:
            raise ValueError("Node candidate changed")
        old_override = NODE_OVERRIDE.read_text() if NODE_OVERRIDE.exists() else None
    # Apply only exact candidates visible at the user's last check.
    for name, candidate in checked.items():
        if name in (NODE_NAME, MISE_NAME, PYTHON_NAME, VOICE_PACKAGE):
            continue
        if name not in current or not newer(current[name], candidate) or inventory.npm_latest(name) != candidate:
            raise ValueError("Candidate changed")
        targets[name] = candidate
    npm_change = targets != current
    restart_needed = npm_change or node_change or mise_change or python_change
    if not restart_needed and not voice_change:
        return
    stage = Path(tempfile.mkdtemp(prefix=".update-", dir=APP.parent)) if npm_change else None
    voice_stage = None
    swapped = False
    voice_swapped = False
    override_written = False
    try:
        if voice_change:
            voice_stage = Path(tempfile.mkdtemp(prefix='.voice-update-', dir=VOICE.parent))
        if mise_change:
            mise_stage = Path(tempfile.mkdtemp(prefix=".faceboard-mise-", dir=MISE.parent)) / "mise"
            shutil.copy2(MISE, mise_stage)
            # Signature verification is handled by the official self-updater.
            command([mise_stage, "self-update", "--no-plugins", "--yes", checked[MISE_NAME]], timeout=120)
            if mise_version(mise_stage) != numeric(checked[MISE_NAME]):
                raise ValueError("mise verification failed")
        if python_change:
            install_python(target_python,mise_stage or MISE)
        if node_change:
            if mise_stage is not None:
                install_node(target_node, mise_stage)
            else:
                install_node(target_node)
        if stage is not None:
            if mise_stage is not None:
                stage_install(stage, targets, target_node, mise_stage)
            else:
                stage_install(stage, targets, target_node)
        if voice_stage is not None:
            stage_voice(voice_stage, checked[VOICE_PACKAGE], target_node, mise_stage or MISE)
        if voice_change and (voice_installed() != voice_current or not voice_ready()):
            raise ValueError('Voice package or provider changed')
        if installed() != current or not idle_call():
            raise ValueError("Faceboard changed or call started")
        if python_change and python_config() != (python, python_raw, python_span):
            raise ValueError("Python pin changed")
        if node_change and node_command() != (node, effective):
            raise ValueError("Node pin changed")
        try:
            if mise_stage is not None:
                exchange(MISE, mise_stage)
                mise_swapped = True
            if stage is not None:
                exchange(APP, stage)
                swapped = True
            if voice_stage is not None:
                exchange(VOICE, voice_stage)
                voice_swapped = True
            if python_change:
                atomic_text(PYTHON_CONFIG,python_text(python,python_raw,python_span,target_python))
                python_written = True
                if inventory.mise_current("python") != target_python:
                    raise ValueError("Python version not active")
            if node_change:
                new_start = effective.replace("node@" + node + " ", "node@" + target_node + " ", 1)
                atomic_text(NODE_OVERRIDE, "[Service]\nExecStart=\nExecStart=" + new_start + "\n")
                override_written = True
                command(["systemctl", "--user", "daemon-reload"])
            if restart_needed:
                command(["systemctl", "--user", "restart", UNIT], timeout=35)
            if voice_change and (voice_installed() != checked[VOICE_PACKAGE] or not voice_ready()):
                raise RuntimeError('Voice update verification failed')
            if not healthy() or (node_change and running_node() != target_node):
                raise RuntimeError("Health check failed")
        except Exception:
            if python_written:
                atomic_text(PYTHON_CONFIG,python_raw)
            if override_written:
                if old_override is None:
                    NODE_OVERRIDE.unlink()
                else:
                    atomic_text(NODE_OVERRIDE, old_override)
            if voice_swapped:
                exchange(VOICE, voice_stage)
                voice_swapped = False
            if swapped:
                exchange(APP, stage)
                swapped = False
            if mise_swapped:
                exchange(MISE, mise_stage)
                mise_swapped = False
            if override_written:
                command(["systemctl", "--user", "daemon-reload"])
            if restart_needed:
                command(["systemctl", "--user", "restart", UNIT], timeout=35)
            if not healthy():
                raise RuntimeError("Rollback health check failed")
            raise
        if stage is not None:
            backup = APP.parent / ("previous-" + stage.name.removeprefix(".update-"))
            os.rename(stage, backup)
        if voice_stage is not None:
            backup = VOICE.parent / ('previous-voice-' + voice_stage.name.removeprefix('.voice-update-'))
            os.rename(voice_stage, backup)
    finally:
        if stage is not None and not swapped and stage.exists():
            shutil.rmtree(stage)
        if voice_stage is not None and not voice_swapped and voice_stage.exists():
            shutil.rmtree(voice_stage)
        if mise_stage is not None and not mise_swapped:
            shutil.rmtree(mise_stage.parent)


def validate_plan(checked):
    if (not isinstance(checked, dict) or not checked or set(checked) - (set(PACKAGES) | {NODE_NAME, MISE_NAME, PYTHON_NAME, VOICE_PACKAGE}) or
            any(numeric(v) is None for v in checked.values())):
        raise ValueError("Invalid update plan")
    return checked


def worker(plan):
    STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with LOCK.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        write_state("running")
        try:
            update(validate_plan(plan))
        except Exception:
            write_state("failed")
        else:
            write_state("complete")


def queue(plan):
    validate_plan(plan)
    if not supported() or not active() or not idle_call():
        raise ValueError("Update unavailable")
    current = installed()
    if VOICE_PACKAGE in plan:
        if not voice_ready():
            raise ValueError('Select Muse before the voice package update')
        current[VOICE_PACKAGE] = voice_installed()
    if NODE_NAME in plan:
        current[NODE_NAME] = node_command()[0]
    if MISE_NAME in plan:
        current[MISE_NAME] = ".".join(map(str, mise_version(MISE)))
    if PYTHON_NAME in plan:
        current[PYTHON_NAME] = python_config()[0]
    comparators = {MISE_NAME: mise_newer, PYTHON_NAME:python_newer}
    if any(name not in current or not comparators.get(name,newer)(current[name], value) for name, value in plan.items()):
        raise ValueError("Invalid candidate")
    if status() == "running":
        raise ValueError("Update already running")
    # Only one fixed transient user service; it survives Faceboard's restart.
    # No installation occurs in the web server's process group.
    write_state("running")
    try:
        command(["systemd-run", "--user", "--collect", "--unit=" + JOB,
             "--property=RuntimeMaxSec=900", "--setenv=FACEBOARD_APP_ROOT=" + str(APP / "node_modules/faceboard"),
             "/usr/bin/python3", str(Path(__file__).resolve()), json.dumps(plan, separators=(",", ":"))],
            timeout=8)
    except (OSError, subprocess.SubprocessError):
        write_state("failed")
        raise
    return {"ok": True, "updateStatus": "running"}


if __name__ == "__main__":
    if os.getuid() == 0:
        sys.exit(2)
    worker(json.loads(sys.argv[1]))
