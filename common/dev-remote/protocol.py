"""Fixture-only RPC schema, shared by the remote bridge and local client."""
import json
import os
import re
import socket
import stat
from pathlib import Path

MAX = 8192
MARKER = "faceboard-dev-rpc-v1"
FIXTURE_TASK = "Append the approved fixture README line and verify it."
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", re.ASCII)
ALIAS = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,47}", re.ASCII)
STATES = {"queued", "running", "succeeded", "failed", "cancelled", "timed_out", "interrupted"}
ERRORS = {"invalid", "unsupported", "not_approved", "busy", "not_found", "state_limit", "unavailable"}


def exact(value, keys):
    return type(value) is dict and set(value) == set(keys)


def valid_id(value):
    return isinstance(value, str) and UUID.fullmatch(value) is not None


def valid_alias(value):
    return isinstance(value, str) and ALIAS.fullmatch(value) is not None


def parse(data):
    if not isinstance(data, bytes) or len(data) > MAX:
        raise ValueError("message size")
    # Strict JSON, including rejection of duplicate keys and constants.
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result
    def constant(_):
        raise ValueError("invalid constant")
    return json.loads(data, object_pairs_hook=pairs, parse_constant=constant)


def encode(value):
    raw = json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode() + b"\n"
    if len(raw) > MAX:
        raise ValueError("message size")
    return raw


def validate_request(value):
    if type(value) is not dict or type(value.get("version")) is not int or value["version"] != 1:
        raise ValueError("version")
    op = value.get("operation")
    if op == "discover" and exact(value, {"version", "operation"}):
        return value
    if op == "submit_dev_job" and exact(value, {"version", "operation", "repoAlias", "task", "requestId"}):
        task = value["task"]
        if (valid_alias(value["repoAlias"]) and valid_id(value["requestId"]) and
                task == FIXTURE_TASK and isinstance(task, str) and 0 < len(task) <= 1024 and
                not any(ord(c) < 32 or ord(c) == 127 for c in task)):
            return value
    if op in ("job_status", "cancel_job") and exact(value, {"version", "operation", "jobId"}) and valid_id(value["jobId"]):
        return value
    raise ValueError("request")


def validate_response(value, request):
    if type(value) is not dict or type(value.get("version")) is not int or value["version"] != 1 or type(value.get("ok")) is not bool:
        raise ValueError("response")
    if not value["ok"]:
        if exact(value, {"version", "ok", "code"}) and value["code"] in ERRORS:
            return value
        raise ValueError("response")
    if request["operation"] == "discover":
        if not exact(value, {"version", "ok", "capabilities", "mode"}) or value["mode"] != "fixture" or value["capabilities"] != ["submit_dev_job", "job_status", "cancel_job"]:
            raise ValueError("response")
        return value
    if not exact(value, {"version", "ok", "job"}) or not exact(value["job"], {"jobId", "repoAlias", "status", "summary", "prUrl"}):
        raise ValueError("response")
    job = value["job"]
    # Fixture summaries are fixed strings; an untrusted remote process may not
    # smuggle arbitrary text, credentials or a link into the voice model.
    summaries = {
        "queued": "Approved fixture accepted.",
        "running": "Approved fixture accepted.",
        "succeeded": "Fixture README changed and verified; no GitHub request.",
        "failed": "Fixture failed.",
        "cancelled": "Fixture cancelled.",
        "timed_out": "Fixture time limit exceeded.",
        "interrupted": "Worker restarted before completion."
    }
    if (not valid_id(job["jobId"]) or not valid_alias(job["repoAlias"]) or
            job["status"] not in STATES or job["summary"] != summaries[job["status"]] or job["prUrl"] is not None):
        raise ValueError("response")
    if request["operation"] == "submit_dev_job" and job["repoAlias"] != request["repoAlias"]:
        raise ValueError("response mismatch")
    if request["operation"] in ("job_status", "cancel_job") and job["jobId"] != request["jobId"]:
        raise ValueError("response mismatch")
    return value


def unavailable():
    return {"version": 1, "ok": False, "code": "unavailable"}


def public_response(value):
    if not value["ok"]:
        return {"ok": False, "code": value["code"]}
    if "capabilities" in value:
        return {"ok": True, "devJobs": True, "mode": "fixture"}
    job = value["job"]
    return {"ok": True, **{k: job[k] for k in ("jobId", "status", "summary", "prUrl")}}


def worker_request(value, path):
    validate_request(value)
    st, parent = path.lstat(), path.parent.lstat()
    if (not stat.S_ISSOCK(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or
            not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid() or parent.st_mode & 0o077):
        raise ValueError("unsafe socket")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(3)
        conn.connect(str(path))
        conn.sendall(encode(value))
        conn.shutdown(socket.SHUT_WR)
        data = b""
        while not data.endswith(b"\n"):
            fragment = conn.recv(min(1024, MAX+1-len(data)))
            if not fragment:
                raise ValueError("truncated response")
            data += fragment
            if len(data) > MAX:
                raise ValueError("response size")
    return validate_response(parse(data), value)
