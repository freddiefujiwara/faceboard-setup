"""Operator-opt-in synthetic model/Git pipeline. No API, push or real GitHub."""
import json
import os
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dev-pipeline"))
from pipeline import build_fixture, verify_fixture, TASK, EXPECTED, JOB, FIXTURE_REPO


MARKER = b"faceboard-pipeline-fixture-v1\n"
SUMMARY = "Fixture README changed and verified; no GitHub request."


def private_dir(path):
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError("unsafe directory")
    return path


def private_data(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_nlink != 1:
            raise ValueError("unsafe artifact")
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("artifact limit")
    return data


def durable_write(path, data):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def setup_state(state, pipeline):
    """Separate baseline and pipeline state; never reinterpret old success."""
    marker = state / ".pipeline-fixture"
    artifacts = state / "artifacts"
    if not pipeline:
        if os.path.lexists(marker) or os.path.lexists(artifacts):
            raise ValueError("pipeline state requires opt-in")
        return
    if not os.path.lexists(marker):
        if any(state.glob("*.json")) or os.path.lexists(artifacts):
            raise ValueError("use distinct private pipeline state")
        durable_write(marker, MARKER)
        sync_dir(state)
    if private_data(marker, 128) != MARKER:
        raise ValueError("invalid pipeline state")
    artifacts.mkdir(mode=0o700, exist_ok=True)
    private_dir(artifacts)


def remove_artifact(state, job):
    if not isinstance(job, str) or not JOB.fullmatch(job):
        raise ValueError("invalid job")
    root = private_dir(state / "artifacts")
    path = root / job
    if os.path.lexists(path):
        private_dir(path)
        shutil.rmtree(path)
        sync_dir(root)


def proposal_at(state, job):
    if not isinstance(job, str) or not JOB.fullmatch(job):
        raise ValueError("invalid job")
    if private_data(state / ".pipeline-fixture", 128) != MARKER:
        raise ValueError("invalid pipeline state")
    path = private_dir(private_dir(state / "artifacts") / job)
    if sorted(p.name for p in path.iterdir()) != [job + ".bundle", "proposal.json"]:
        raise ValueError("invalid artifact")
    private_data(path / (job + ".bundle"), 1024 * 1024)
    provided = json.loads(private_data(path / "proposal.json", 8192))
    if type(provided) is not dict or provided.get("jobId") != job or provided.get("repository") != FIXTURE_REPO:
        raise ValueError("invalid proposal")
    return path, provided


def reconcile(state, jobs):
    """Clear partial/non-success artifacts after restart, deny missing success."""
    root = private_dir(state / "artifacts")
    for path in root.iterdir():
        if path.name.startswith(".stage-"):
            private_dir(path)
            shutil.rmtree(path)
        elif JOB.fullmatch(path.name) and path.name in jobs:
            if jobs[path.name]["status"] != "succeeded":
                remove_artifact(state, path.name)
        else:
            raise ValueError("unknown artifact")
    for job, info in jobs.items():
        if info["status"] == "succeeded":
            # No Git execution during status startup; operator review validates
            # the exact durable bundle again before displaying the proposal.
            proposal_at(state, job)
    sync_dir(root)


def synthetic_generate():
    # The actual model tool-loop is exercised with deterministic function
    # calls. No model transport object, external API key or network is used.
    def tool(name, args=None):
        return {"candidates": [{"content": {"role": "model", "parts": [
            {"functionCall": {"name": name, "args": args or {}}, "thoughtSignature": "fixture-signature"}
        ]}}]}
    responses = iter([tool("read_readme"), tool("replace_readme", {"text": EXPECTED}),
                      tool("run_checks"), tool("finish")])
    return lambda *_: next(responses)


def run(state, *, task, job, cancel, deadline):
    if task != TASK or not isinstance(job, str) or not JOB.fullmatch(job):
        raise ValueError("not approved")
    def stopped():
        return cancel.is_set() or time.monotonic() >= deadline
    def check():
        if cancel.is_set():
            raise InterruptedError
        if time.monotonic() >= deadline:
            raise TimeoutError
    check()
    root = private_dir(state / "artifacts")
    final = root / job
    if os.path.lexists(final):
        raise ValueError("artifact exists")
    # Temporary staging and atomic rename within a private directory. On
    # cancellation/error, no durable success is returned and staging is removed.
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=root) as tmp:
        stage = Path(tmp)
        result = build_fixture(stage, task=task, job_id=job, generate=synthetic_generate(), cancel=stopped)
        check()
        if result["status"] != "awaiting_fixture_approval" or result["prUrl"] is not None:
            raise ValueError("pipeline failed")
        proposed = result["proposal"]
        if not verify_fixture(stage, proposed=proposed):
            raise ValueError("proposal verification failed")
        check()
        bundle = stage / (job + ".bundle")
        private_data(bundle, 1024 * 1024)
        fd = os.open(bundle, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        durable_write(stage / "proposal.json", json.dumps(proposed, sort_keys=True, ensure_ascii=True,
                                                           separators=(",", ":")).encode() + b"\n")
        sync_dir(stage)
        check()
        os.rename(stage, final)
        sync_dir(root)


def review(state, job, info):
    """Read-only operator entrypoint. No publication and no socket method."""
    if type(info) is not dict or info.get("jobId") != job or info.get("status") != "succeeded" or info.get("summary") != SUMMARY or info.get("prUrl") is not None:
        raise ValueError("not succeeded")
    path, proposed = proposal_at(state, job)
    # verify_fixture uses private temporary Git clone beneath its input.
    # Copy exact bounded bundle to a fresh private scratch path, so review
    # never writes to the durable artifact directory.
    with tempfile.TemporaryDirectory(prefix="faceboard-review-") as folder:
        scratch = Path(folder)
        durable_write(scratch / (job + ".bundle"), private_data(path / (job + ".bundle"), 1024 * 1024))
        if not verify_fixture(scratch, proposed=proposed):
            raise ValueError("proposal verification failed")
    return {"ok": True, "jobId": job, "proposal": proposed, "prUrl": None}
