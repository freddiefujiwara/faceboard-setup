#!/usr/bin/env python3
"""Fixture-only development runner. No real repos, CLI credentials, push or network."""
import argparse
import json
import os
import re
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

FIXTURE_TASK = "Append the approved fixture README line and verify it."
BASE_README = b"# Development fixture\n"
EXPECTED_README = BASE_README + b"Fixture verification passed.\n"
MAX_OUTPUT = 16384
MAX_ADAPTER = 65536
TIME_LIMIT = 15
GIT = "/usr/bin/git"
BWRAP = "/usr/bin/bwrap"
PRLIMIT = "/usr/bin/prlimit"
JOB = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", re.ASCII)


class RunnerError(Exception):
    __slots__ = ("code",)
    def __init__(self, code):
        self.code = code


def private_dir(path):
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise RunnerError("unsafe_directory")
    return path


def read_file(path, max_size):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > max_size:
            raise RunnerError("unsafe_file")
        data = f.read(max_size + 1)
    if len(data) > max_size:
        raise RunnerError("file_limit")
    return data


def git_env(home):
    # No inherited environment, config, credential helper, hooks, or network protocol.
    return {"HOME": str(home), "XDG_CONFIG_HOME": str(home), "PATH": "/usr/bin:/bin",
            "LANG": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "file",
            "GIT_AUTHOR_NAME": "Faceboard Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "Faceboard Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}


def git(cwd, home, *args):
    # Callers use only fixed operations on generated local directories.
    result = subprocess.run([GIT, "-c", "core.hooksPath=/dev/null", "-c", "credential.helper=", *args],
                            cwd=cwd, env=git_env(home), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8)
    if result.returncode or len(result.stdout) > MAX_OUTPUT or len(result.stderr) > MAX_OUTPUT:
        raise RunnerError("git_failed")
    return result.stdout


def create_fixture(root, home):
    repo = root / "source"
    repo.mkdir(mode=0o700)
    git(repo, home, "init", "--initial-branch=main", "--template=")
    (repo / "README.md").write_bytes(BASE_README)
    git(repo, home, "add", "--", "README.md")
    git(repo, home, "commit", "-m", "Initial fixture")
    return repo


def adapter_copy(path, destination):
    # Never bind the operator's arbitrary directory. Copy the approved single
    # regular executable into a private path; it receives only task JSON.
    st = path.lstat()
    if (not stat.S_ISREG(st.st_mode) or st.st_uid not in (0, os.getuid()) or
            st.st_mode & 0o022 or not st.st_mode & 0o100):
        raise RunnerError("unsafe_adapter")
    data = read_file(path, MAX_ADAPTER)
    destination.write_bytes(data)
    destination.chmod(0o500)


def sandbox_command(worktree, adapter):
    base = [PRLIMIT, "--as=1073741824", "--cpu=10", "--fsize=1048576", "--nofile=64", "--",
            BWRAP, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
            "--ro-bind", "/usr", "/usr"]
    # Merged-/usr Ubuntu and compatible Linux layouts. Do not mount /etc.
    for name in ("/bin", "/lib", "/lib64", "/sbin"):
        if os.path.islink(name):
            target = os.readlink(name)
            if not target.startswith("usr/") and not target.startswith("/usr/"):
                raise RunnerError("unsupported_runtime")
            base += ["--symlink", target, name]
        elif os.path.isdir(name):
            base += ["--ro-bind", name, name]
    return base + ["--proc", "/proc", "--dev", "/dev", "--size", "16777216", "--tmpfs", "/tmp",
                   "--size", "16777216", "--tmpfs", "/home",
                   "--dir", "/home/runner", "--dir", "/runner",
                   "--ro-bind", str(adapter), "/runner/adapter",
                   "--bind", str(worktree), "/work", "--remount-ro", "/", "--chdir", "/work",
                   "--clearenv", "--setenv", "PWD", "/work", "--setenv", "HOME", "/home/runner", "--setenv", "PATH", "/usr/bin:/bin",
                   "--setenv", "LANG", "C.UTF-8", "--setenv", "XDG_CONFIG_HOME", "/home/runner",
                   "--setenv", "TMPDIR", "/tmp", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
                   "--", "/runner/adapter"]


def bounded_process(command, task, *, timeout=TIME_LIMIT, output_limit=MAX_OUTPUT, cancel=lambda: False):
    """Never return process output; enforce combined byte cap and wall timeout."""
    if not 0 < timeout <= 60 or not 0 < output_limit <= MAX_OUTPUT:
        raise RunnerError("invalid_limit")
    raw = json.dumps({"version": 1, "task": task}, ensure_ascii=True, separators=(",", ":")).encode()
    if len(raw) > 4096:
        raise RunnerError("task_limit")
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, start_new_session=True)
    try:
        # Tiny bounded stdin (< PIPE_BUF), before the output reader starts.
        try:
            process.stdin.write(raw)
            process.stdin.close()
        except BrokenPipeError:
            pass
        deadline = time.monotonic() + timeout
        total = 0
        with selectors.DefaultSelector() as sel:
            sel.register(process.stdout, selectors.EVENT_READ)
            sel.register(process.stderr, selectors.EVENT_READ)
            while sel.get_map():
                if cancel():
                    raise RunnerError("cancelled")
                if time.monotonic() >= deadline:
                    raise RunnerError("timed_out")
                for key, _ in sel.select(min(0.1, max(0, deadline-time.monotonic()))):
                    data = os.read(key.fd, min(4096, output_limit-total+1))
                    if not data:
                        sel.unregister(key.fileobj)
                        continue
                    total += len(data)
                    if total > output_limit:
                        raise RunnerError("output_limit")
            # A process may close its pipe and keep running; bound wait too.
            while process.poll() is None:
                if cancel():
                    raise RunnerError("cancelled")
                if time.monotonic() >= deadline:
                    raise RunnerError("timed_out")
                time.sleep(.02)
        if process.returncode:
            raise RunnerError("sandbox_or_adapter_failed")
    finally:
        # Kill the parent/process group even after normal exit, and bwrap's
        # private PID namespace tears down descendants. No detached job survives.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)
        for stream in (process.stdin, process.stdout, process.stderr):
            stream.close()


def run_fixture(state, *, task, job_id, adapter=None, cancel=lambda: False, execute=bounded_process, retain_bundle=False):
    """Fixed pipeline; execute substitution exists for tests only, not CLI/API."""
    if os.getuid() == 0:
        raise RunnerError("unprivileged_required")
    if task != FIXTURE_TASK or not isinstance(job_id, str) or not JOB.fullmatch(job_id):
        raise RunnerError("not_approved")
    private_dir(state)
    bundled = Path(__file__).with_name("fixture-adapter.py")
    # The installed adapter path is operator configuration, never a job argument.
    adapter = bundled if adapter is None else adapter
    with tempfile.TemporaryDirectory(prefix="job-" + job_id + "-", dir=state) as folder:
        root = private_dir(Path(folder))
        home = root / "home"; home.mkdir(mode=0o700)
        repo = create_fixture(root, home)
        # Clone local fixture into dedicated fresh repo with no inherited settings.
        clone = root / "clone"
        git(root, home, "clone", "--no-local", "--no-hardlinks", "--template=", "--", str(repo), str(clone))
        git(clone, home, "remote", "remove", "origin")
        branch = "faceboard-job-" + job_id
        checkout = root / "checkout"
        git(clone, home, "worktree", "add", "-b", branch, str(checkout), "main")
        # The sandbox does not receive any .git metadata, other files or auth.
        sandbox_tree = root / "sandbox"; sandbox_tree.mkdir(mode=0o700)
        (sandbox_tree / "README.md").write_bytes(read_file(checkout / "README.md", 1024))
        runner = root / "adapter"
        adapter_copy(adapter, runner)
        execute(sandbox_command(sandbox_tree, runner), task, cancel=cancel)
        if cancel():
            raise RunnerError("cancelled")
        # Exact allowed fixture tree and bytes. No symlinks/hardlinks/submodules.
        if sorted(p.name for p in sandbox_tree.iterdir()) != ["README.md"]:
            raise RunnerError("unexpected_files")
        if read_file(sandbox_tree / "README.md", 1024) != EXPECTED_README:
            raise RunnerError("verification_failed")
        (checkout / "README.md").write_bytes(EXPECTED_README)
        # Trusted fixed test before commit, not commands from repo or agent.
        if git(checkout, home, "diff", "--check") != b"":
            raise RunnerError("test_failed")
        if git(checkout, home, "status", "--porcelain=v1", "-uall") != b" M README.md\n":
            raise RunnerError("unexpected_diff")
        git(checkout, home, "add", "--", "README.md")
        git(checkout, home, "commit", "-m", "Verify fixture README")
        changed = git(checkout, home, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD")
        if changed != b"README.md\n" or git(checkout, home, "status", "--porcelain=v1", "-uall"):
            raise RunnerError("verification_failed")
        if git(repo, home, "show", "main:README.md") != BASE_README:
            raise RunnerError("source_changed")
        commit = git(checkout, home, "rev-parse", "HEAD").strip().decode("ascii")
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise RunnerError("invalid_commit")
        result = {"status": "succeeded", "summary": "Local fixture Git branch committed and verified; no push.",
                  "commit": commit, "branch": branch, "prUrl": None}
        if retain_bundle:
            base = git(repo,home,"rev-parse","main").strip().decode("ascii")
            if not re.fullmatch(r"[0-9a-f]{40}",base):
                raise RunnerError("invalid_commit")
            # Bundle only generated fixture Git history, not user files.
            bundle = root / "fixture.bundle"
            git(clone,home,"bundle","create",str(bundle),"refs/heads/main","refs/heads/"+branch)
            data = read_file(bundle,1024*1024)
            saved = state / (job_id+".bundle")
            fd=os.open(saved,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,"wb") as output:
                output.write(data)
            result.update(baseSha=base,bundleName=saved.name)
        return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", required=True, type=Path)
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(4097)
        if len(raw) > 4096:
            raise RunnerError("task_limit")
        request = json.loads(raw)
        if type(request) is not dict or set(request) != {"version", "task", "jobId"} or type(request["version"]) is not int or request["version"] != 1:
            raise RunnerError("invalid_request")
        result = run_fixture(args.state, task=request["task"], job_id=request["jobId"])
        print(json.dumps({"ok": True, **result}, separators=(",", ":")))
        return 0
    except RunnerError as e:
        print(json.dumps({"ok": False, "code": e.code}, separators=(",", ":")))
    except Exception:
        print('{"ok":false,"code":"runner_failed"}')
    return 1


if __name__ == "__main__":
    sys.exit(main())
