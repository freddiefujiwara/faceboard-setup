"""Fixture-only PR publication contract; there is deliberately no external writer."""
import re
import hashlib
import json
from hmac import compare_digest

SHA = re.compile(r"[0-9a-f]{40}",re.ASCII)
JOB = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}",re.ASCII)
REPO = re.compile(r"freddiefujiwara/[A-Za-z0-9][A-Za-z0-9_.-]{0,79}",re.ASCII)

def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode()

def proposal(*, repo, job_id, base_sha, commit_sha, changed_paths, tests_passed):
    if not isinstance(repo,str) or not REPO.fullmatch(repo) or not isinstance(job_id,str) or not JOB.fullmatch(job_id):
        raise ValueError("not_approved")
    if not isinstance(base_sha,str) or not SHA.fullmatch(base_sha) or not isinstance(commit_sha,str) or not SHA.fullmatch(commit_sha) or base_sha==commit_sha:
        raise ValueError("invalid_commit")
    if changed_paths!=["README.md"] or tests_passed is not True:
        raise ValueError("checks_required")
    value={"version":1,"operation":"create_pull_request","repository":repo,"jobId":job_id,
           "base":"main","head":"faceboard-job-"+job_id,"baseSha":base_sha,"commitSha":commit_sha,
           "changedPaths":["README.md"],"testsPassed":True}
    return {**value,"digest":hashlib.sha256(canonical(value)).hexdigest()}

def validate(proposed, approved_digest, *, registered_repo, actual_base, actual_commit, actual_paths, actual_tests):
    if type(proposed) is not dict or not isinstance(approved_digest,str):
        raise ValueError("approval_required")
    expected=proposal(repo=registered_repo,job_id=proposed.get("jobId"),base_sha=actual_base,commit_sha=actual_commit,
                      changed_paths=actual_paths,tests_passed=actual_tests)
    if canonical(expected)!=canonical(proposed) or not compare_digest(expected["digest"],approved_digest):
        raise ValueError("approval_required")
    # This only verifies the contract. A trusted separately authorized broker
    # must independently re-check Git, create the job branch without force,
    # and create a PR by fixed API call. No token or writer exists here.
    return {"ok":True,"status":"ready_for_authorized_broker","prUrl":None}
