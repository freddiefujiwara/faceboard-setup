#!/usr/bin/env python3
"""Local-only development-job fixture worker. Never starts a shell or accesses GitHub."""
import argparse
import fcntl
import json
import os
import re
import socket
import socketserver
import signal
import struct
import stat
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
# Pipeline worker bundle is copied adjacent to its fixed modules.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

LIMIT = 8192
FIXTURE_TASK = "Append the approved fixture README line and verify it."
FIXTURE_LINE = "Fixture verification passed.\n"
MAX_JOBS = 100
TERMINAL = {"succeeded", "failed", "cancelled", "timed_out", "interrupted"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", re.ASCII)
ALIAS = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,47}", re.ASCII)


def safe_directory(path, *, create=False):
    if create:
        path.mkdir(mode=0o700, parents=False, exist_ok=True)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError("unsafe directory")
    return path


def read_private(path, limit=LIMIT):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError("unsafe file")
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("file limit")
    return json.loads(raw)


def exact(value, keys):
    return type(value) is dict and set(value) == set(keys)


def load_approval(path):
    data = read_private(path)
    if (not exact(data, {"version", "repoAlias", "task", "mode"}) or
            type(data["version"]) is not int or data["version"] != 1 or
            data["mode"] != "fixture" or
            not isinstance(data["repoAlias"], str) or not ALIAS.fullmatch(data["repoAlias"]) or
            data["task"] != FIXTURE_TASK):
        raise ValueError("invalid fixture approval")
    return data


def is_id(value):
    return isinstance(value, str) and UUID.fullmatch(value) is not None


def ok(**fields):
    return {"version": 1, "ok": True, **fields}


def rejected(code):
    return {"version": 1, "ok": False, "code": code}


def public(job):
    return {key: job[key] for key in ("jobId", "repoAlias", "status", "summary", "prUrl")}


def fixture(workdir, cancel, deadline):
    """A fixture, not an autonomous coding executor. No supplied text is executed."""
    def check():
        if cancel.is_set():
            raise InterruptedError
        if time.monotonic() >= deadline:
            raise TimeoutError
    check()
    readme = workdir / "README.md"
    readme.write_text("# Development fixture\n", encoding="utf-8")
    check()
    with readme.open("a", encoding="utf-8") as f:
        f.write(FIXTURE_LINE)
    check()
    if readme.read_text(encoding="utf-8") != "# Development fixture\n" + FIXTURE_LINE:
        raise ValueError
    check()


class Jobs:
    def __init__(self, state, approval, *, timeout=30, run=fixture, pipeline=False, mode="fixture", terminal=None, max_jobs=MAX_JOBS, accepted_summary="Approved fixture accepted."):
        self.state = safe_directory(state, create=True)
        self.approval = approval
        self.timeout = timeout
        self.run = run
        self.pipeline = pipeline
        self.mode = mode
        self.terminal = TERMINAL if terminal is None else terminal
        self.max_jobs = max_jobs
        self.accepted_summary = accepted_summary
        if mode not in {"fixture", "local-readme"} or pipeline and mode != "fixture":
            raise ValueError("invalid mode")
        if mode == "fixture" and os.path.lexists(self.state / ".local-readme"):
            raise ValueError("local state requires local worker")
        # Lazy import so legacy standalone installation remains functional.
        if pipeline:
            import pipeline_fixture
            pipeline_fixture.setup_state(self.state, True)
        elif os.path.lexists(self.state / ".pipeline-fixture") or os.path.lexists(self.state / "artifacts"):
            raise ValueError("pipeline state requires opt-in")
        self.lock = threading.Lock()
        self.jobs = {}
        self.cancel = {}
        self.active = None
        self.threads = []
        for path in sorted(self.state.glob("*.json")):
            if len(self.jobs) >= self.max_jobs:
                raise ValueError("state limit")
            job = read_private(path)
            if not exact(job, {"jobId", "requestId", "repoAlias", "status", "summary", "prUrl"}):
                raise ValueError("invalid state")
            if (not is_id(job["jobId"]) or not is_id(job["requestId"]) or
                    path.name != job["jobId"] + ".json" or job["repoAlias"] != approval["repoAlias"] or
                    not isinstance(job["summary"], str) or len(job["summary"]) > 200 or job["prUrl"] is not None or
                    job["status"] not in self.terminal | {"queued", "running"}):
                raise ValueError("invalid state")
            if job["status"] not in self.terminal:
                job["status"] = "interrupted"
                job["summary"] = "Worker restarted before completion."
                self.save(job)
            self.jobs[job["jobId"]] = job
        if pipeline:
            pipeline_fixture.reconcile(self.state, self.jobs)

    def save(self, job):
        fd, name = tempfile.mkstemp(prefix=".state-", dir=self.state)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(job, f, ensure_ascii=True, separators=(",", ":"))
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, self.state / (job["jobId"] + ".json"))
            fd = os.open(self.state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            Path(name).unlink(missing_ok=True)

    def dispatch(self, request):
        if type(request) is not dict or type(request.get("version")) is not int or request["version"] != 1:
            return rejected("invalid")
        op = request.get("operation")
        with self.lock:
            if op == "discover" and exact(request, {"version", "operation"}):
                return ok(capabilities=["submit_dev_job", "job_status", "cancel_job"], mode=self.mode)
            if op == "submit_dev_job" and exact(request, {"version", "operation", "repoAlias", "task", "requestId"}):
                if (request["repoAlias"] != self.approval["repoAlias"] or request["task"] != self.approval["task"] or
                        not is_id(request["requestId"])):
                    return rejected("not_approved")
                for job in self.jobs.values():
                    if job["requestId"] == request["requestId"]:
                        return ok(job=public(job))
                if self.active is not None:
                    return rejected("busy")
                if len(self.jobs) >= self.max_jobs:
                    return rejected("state_limit")
                job_id = str(uuid.uuid4())
                job = {"jobId": job_id, "requestId": request["requestId"], "repoAlias": self.approval["repoAlias"],
                       "status": "queued", "summary": self.accepted_summary, "prUrl": None}
                self.save(job)
                self.jobs[job_id] = job
                event = threading.Event()
                self.cancel[job_id] = event
                self.active = job_id
                thread = threading.Thread(target=self.execute, args=(job_id, event), daemon=True)
                self.threads.append(thread)
                thread.start()
                return ok(job=public(job))
            if op in ("job_status", "cancel_job") and exact(request, {"version", "operation", "jobId"}):
                if not is_id(request["jobId"]) or request["jobId"] not in self.jobs:
                    return rejected("not_found")
                job = self.jobs[request["jobId"]]
                if op == "cancel_job" and job["jobId"] == self.active:
                    self.cancel[job["jobId"]].set()
                return ok(job=public(job))
        return rejected("unsupported")

    def execute(self, job_id, event):
        with self.lock:
            job = self.jobs[job_id]
            job["status"] = "running"
            self.save(job)
        deadline = time.monotonic() + self.timeout
        status, summary = "failed", "Fixture failed."
        try:
            if self.pipeline:
                import pipeline_fixture
                pipeline_fixture.run(self.state, task=self.approval["task"], job=job_id, cancel=event, deadline=deadline)
            else:
                with tempfile.TemporaryDirectory(prefix="fixture-", dir=self.state) as folder:
                    self.run(Path(folder), event, deadline)
            status, summary = "succeeded", "Fixture README changed and verified; no GitHub request."
        except InterruptedError:
            status, summary = "cancelled", "Fixture cancelled."
        except TimeoutError:
            status, summary = "timed_out", "Fixture time limit exceeded."
        except Exception:
            pass
        with self.lock:
            if event.is_set():
                status, summary = "cancelled", "Fixture cancelled."
            elif time.monotonic() >= deadline:
                status, summary = "timed_out", "Fixture time limit exceeded."
            if self.pipeline and status != "succeeded":
                try:
                    import pipeline_fixture
                    pipeline_fixture.remove_artifact(self.state, job_id)
                except Exception:
                    status, summary = "failed", "Fixture failed."
            job["status"], job["summary"] = status, summary
            self.save(job)
            self.active = None
            self.cancel.pop(job_id, None)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(3)
        try:
            _, uid, _ = struct.unpack("3i", self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
            if uid != os.getuid():
                return
            line = self.rfile.readline(LIMIT + 1)
            if not line.endswith(b"\n") or len(line) > LIMIT:
                return
            result = self.server.jobs.dispatch(json.loads(line))
        except Exception:
            result = rejected("invalid")
        try:
            self.wfile.write(json.dumps(result, ensure_ascii=True, separators=(",", ":")).encode() + b"\n")
        except OSError:
            pass


def serve(socket_path, jobs):
    safe_directory(socket_path.parent)
    # Refuse an existing socket rather than unlinking another live worker.
    if os.path.lexists(socket_path):
        raise ValueError("socket exists")
    previous = os.umask(0o077)
    try:
        with socketserver.UnixStreamServer(str(socket_path), Handler) as server:
            server.jobs = jobs
            os.chmod(socket_path, 0o600)
            st = socket_path.lstat()
            try:
                server.serve_forever(poll_interval=0.1)
            finally:
                if socket_path.exists() and socket_path.lstat().st_ino == st.st_ino:
                    socket_path.unlink()
    finally:
        os.umask(previous)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "review":
        parser = argparse.ArgumentParser()
        parser.add_argument("job_id")
        parser.add_argument("--state", required=True, type=Path)
        args = parser.parse_args(argv[1:])
        try:
            if os.getuid() == 0 or not is_id(args.job_id):
                raise ValueError("not authorized")
            import pipeline_fixture
            state = safe_directory(args.state)
            result = pipeline_fixture.review(state, args.job_id, read_private(state / (args.job_id + ".json")))
            print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
            return 0
        except Exception:
            print('{"ok":false,"code":"unavailable"}')
            return 1
    parser = argparse.ArgumentParser()
    parser.add_argument("--socket", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--approval", required=True, type=Path)
    parser.add_argument("--pipeline-fixture", action="store_true")
    args = parser.parse_args(argv)
    lock_fd = None
    try:
        if os.getuid() == 0:
            raise ValueError("unprivileged user required")
        safe_directory(args.state, create=True)
        lock_fd = os.open(args.state / ".worker.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        lock_info = os.fstat(lock_fd)
        if not stat.S_ISREG(lock_info.st_mode) or lock_info.st_uid != os.getuid() or lock_info.st_mode & 0o077:
            raise ValueError("unsafe lock")
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Normal systemd stop removes the socket; after a crash the operator
        # must confirm a stale socket has no live owner before removing it.
        def stop(_signum, _frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, stop)
        serve(args.socket, Jobs(args.state, load_approval(args.approval), pipeline=args.pipeline_fixture))
    except KeyboardInterrupt:
        return 0
    except Exception:
        print("Development fixture worker unavailable.", file=sys.stderr)
        return 1
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
