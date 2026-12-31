"""Synthetic end-to-end model -> isolated Git -> approval-bound publication scaffold."""
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"dev-model"))
sys.path.insert(0,str(ROOT/"dev-runner"))
from model_loop import run_fixture as model_fixture, TASK, BASE, EXPECTED
from pr_contract import proposal, validate, JOB
from runner import run_fixture as git_fixture, private_dir, git, read_file

FIXTURE_REPO="freddiefujiwara/fixture"

def build_fixture(state, *, task, job_id, generate, cancel=lambda:False):
    """No live model request unless a trusted caller explicitly supplies one."""
    if task!=TASK or not isinstance(job_id,str) or not JOB.fullmatch(job_id):
        raise ValueError("not_approved")
    private_dir(state)
    with tempfile.TemporaryDirectory(prefix="model-",dir=state) as folder:
        readme=Path(folder)/"README.md"
        readme.write_text(BASE)
        result=model_fixture(task,generate=generate,read=readme.read_text,replace=readme.write_text,
                             check=lambda:readme.read_text()==EXPECTED,cancel=cancel)
        if result["status"]!="succeeded" or readme.read_text()!=EXPECTED or cancel():
            raise ValueError("fixture_failed")
    artifact=git_fixture(state,task=task,job_id=job_id,cancel=cancel,retain_bundle=True)
    if artifact["status"]!="succeeded":
        raise ValueError("fixture_failed")
    proposed=proposal(repo=FIXTURE_REPO,job_id=job_id,base_sha=artifact["baseSha"],commit_sha=artifact["commit"],
                      changed_paths=["README.md"],tests_passed=True)
    return {"ok":True,"status":"awaiting_fixture_approval","proposal":proposed,"prUrl":None}

@contextmanager
def checked_fixture(state, *, proposed, approved_digest, registered_repo=FIXTURE_REPO):
    """Validate bundle identity, exact diff and tests; never create a remote ref."""
    private_dir(state)
    if registered_repo!=FIXTURE_REPO or type(proposed) is not dict:
        raise ValueError("not_approved")
    job=proposed.get("jobId")
    if not isinstance(job,str) or not JOB.fullmatch(job):
        raise ValueError("not_approved")
    bundle=state/(job+".bundle")
    data=read_file(bundle,1024*1024)
    with tempfile.TemporaryDirectory(prefix="verify-",dir=state) as folder:
        root=Path(folder);home=root/"home";home.mkdir(mode=0o700)
        private_bundle=root/"fixture.bundle";private_bundle.write_bytes(data)
        checkout=root/"checkout"
        git(root,home,"clone","--no-local","--no-hardlinks","--template=","--branch","main","--",str(private_bundle),str(checkout))
        branch="faceboard-job-"+job
        base=git(checkout,home,"rev-parse","main").strip().decode("ascii")
        commit=git(checkout,home,"rev-parse","refs/remotes/origin/"+branch).strip().decode("ascii")
        paths=git(checkout,home,"diff","--name-only",base,commit).decode("utf-8").splitlines()
        passed=(git(checkout,home,"diff","--check",base,commit)==b"" and
                git(checkout,home,"show",base+":README.md")==BASE.encode() and
                git(checkout,home,"show",commit+":README.md")==EXPECTED.encode() and
                git(checkout,home,"rev-parse",commit+"^").strip().decode("ascii")==base)
        validate(proposed,approved_digest,registered_repo=registered_repo,actual_base=base,actual_commit=commit,actual_paths=paths,actual_tests=passed)
        yield root,home,checkout,branch,base,commit


def verify_fixture(state, *, proposed):
    """Integrity check only; this does NOT authorize publication."""
    if type(proposed) is not dict:
        raise ValueError("not_approved")
    with checked_fixture(state,proposed=proposed,approved_digest=proposed.get("digest")):
        return True


def fixture_publish(state, *, proposed, approved_digest, registered_repo=FIXTURE_REPO):
    """Real local Git push into a fresh disposable bare fixture only.
    Production GitHub writer deliberately absent. No real PR URL returned.
    """
    with checked_fixture(state,proposed=proposed,approved_digest=approved_digest,registered_repo=registered_repo) as (root,home,checkout,branch,base,commit):
        # Fixed local bare repo and ref creation only. No real external destination.
        bare=root/"bare";git(root,home,"init","--bare","--initial-branch=main","--template=",str(bare))
        git(checkout,home,"push",str(bare),base+":refs/heads/main")
        git(checkout,home,"push",str(bare),commit+":refs/heads/"+branch)
        if git(bare,home,"rev-parse","refs/heads/"+branch).strip().decode("ascii")!=commit or git(bare,home,"rev-parse","refs/heads/main").strip().decode("ascii")!=base:
            raise ValueError("verification_failed")
        return {"ok":True,"status":"fixture_branch_pushed_verified","prUrl":None}
