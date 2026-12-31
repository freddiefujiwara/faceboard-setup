#!/usr/bin/python3 -I
"""Socket worker prepares README proposals only. Separate explicit operator CLI can publish an approved PR; never executes repository code."""
import argparse
import fcntl
import hmac
import hashlib
import json
import os
import pwd
import re
import shutil
import signal
import stat
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
for module in ("dev-jobs", "dev-trial", "dev-model"):
    sys.path.insert(0, str(ROOT/module))
from worker import Jobs, ALIAS, is_id, safe_directory, serve, read_private, rejected
from trial import approve, prepare_trial, TrialError
from run_trial import private_read
from model_loop import GeminiTrialTransport, ModelError
from pr_contract import validate, canonical

MODE = "local-readme"
SOCKET = "faceboard-dev-local-jobs.sock"
ACCEPTED = "Approved README trial accepted."
AWAITING = "README proposal verified; awaiting operator review. No GitHub write."
PUBLISHED = "Approved README pull request created and verified."
TERMINAL = {"awaiting_review","failed","cancelled","timed_out","interrupted"}
SUMMARIES = {"queued": ACCEPTED, "running": ACCEPTED, "awaiting_review": AWAITING,
             "failed": "README trial failed.", "cancelled": "README trial cancelled.",
             "timed_out": "README trial time limit exceeded.",
             "interrupted": "Worker restarted before completion."}


# Only reviewed literal error codes from these exact internal exception classes
# can be emitted to the operator journal. Never stringify an exception, its
# cause, subprocess output, request data, model response, or credential.
TRIAL_FAILURE_CODES = frozenset({
    "not_approved","unsafe_directory","input_limit","cancelled","git_timeout",
    "git_output_limit","git_failed","unsafe_source","source_limit","timed_out",
    "model_response","model_tool_count","model_arguments","tool_denied","step_limit",
    "invalid_sha","unprivileged_required","job_exists","stale_base","invalid_readme",
    "readme_limit","checks_required","invalid_commit","bundle_limit",
})
MODEL_FAILURE_CODES = frozenset({
    "model_limit","invalid_model","invalid_key","model_redirect","model_response",
    "model_unavailable","model_auth_denied","model_rate_limited","model_request_rejected",
    "model_service_error","model_http_error","not_approved","cancelled","timed_out","model_tool_count",
    "model_arguments","fixture_changed","tool_denied","step_limit",
})
FAILURE_CODES = TRIAL_FAILURE_CODES | MODEL_FAILURE_CODES | {"internal_error","cleanup_failed"}

def failure_code(error):
    allowed = TRIAL_FAILURE_CODES if type(error) is TrialError else MODEL_FAILURE_CODES if type(error) is ModelError else ()
    if allowed and len(error.args)==1 and type(error.args[0]) is str and error.args[0] in allowed:
        return error.args[0]
    return "internal_error"

def report_failure(code):
    # Keep even an accidental caller-provided value out of the journal.
    if type(code) is not str or code not in FAILURE_CODES:
        code="internal_error"
    try:
        print("faceboard-dev-local-failure "+code,file=sys.stderr,flush=True)
    except (OSError, ValueError):
        # Diagnostics never change job/receipt semantics.
        pass


def validate_approval(data):
    keys = {"version","mode","repoAlias","repo","branch","baseSha","task","path",
            "allowPublicFetch","allowModelRead","allowModelCost"}
    if (type(data) is not dict or set(data) != keys or data["mode"] != MODE or
            not isinstance(data["repoAlias"],str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}",data["repoAlias"]) or
            not isinstance(data["task"],str) or data["task"].strip()!=data["task"] or
            any(ord(c)<32 or ord(c)==127 for c in data["task"]) or
            data["allowModelCost"] is not True):
        raise ValueError("not approved")
    # Validates all repository/base/path/task/public/model fields.
    trial_approval(data,str(uuid.uuid4()))
    return dict(data)


def trial_approval(approval, job):
    return approve({k:approval[k] for k in ("version","repo","branch","baseSha","task","path",
                                            "allowPublicFetch","allowModelRead")} | {"jobId":job})


def secure_write(path, data):
    fd = os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(data); f.flush(); os.fsync(f.fileno())


def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)


def model_transport(directory, factory=GeminiTrialTransport, *, use_existing=False, existing_path=None):
    directory = safe_directory(directory)
    cfg = json.loads(private_read(directory/"model.json",1024))
    if (type(cfg) is not dict or set(cfg)!={"version","model"} or
            type(cfg["version"]) is not int or cfg["version"]!=1):
        raise ValueError("invalid config")
    if use_existing:
        if os.path.lexists(directory/"api-key"):
            raise ValueError("ambiguous credential")
        # Operator opt-in only, fixed passwd-home config; no env/path override
        # in CLI. existing_path is an internal synthetic test injection only.
        filename=existing_path or Path(pwd.getpwuid(os.getuid()).pw_dir)/".config/faceboard/gemini-key.json"
        for parent in (filename.parent,filename.parent.parent):
            info=parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o022:
                raise ValueError("unsafe existing key directory")
        value=json.loads(private_read(filename,1024))
        if type(value) is not dict or set(value)!={"apiKey"}:
            raise ValueError("invalid existing key")
        key=value["apiKey"]
    else:
        key=private_read(directory/"api-key",512).decode("ascii").strip()
    if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,256}",key):
        raise ValueError("invalid key")
    return factory(cfg["model"],key)


def approved_request_id(approval):
    # Exactly matches Gemini JSON.stringify([repoAlias, task]), including Unicode.
    raw=hashlib.sha256(json.dumps([approval["repoAlias"],approval["task"]],ensure_ascii=False,separators=(",",":")).encode("utf-8")).hexdigest()
    return raw[:8]+"-"+raw[8:12]+"-4"+raw[13:16]+"-8"+raw[17:20]+"-"+raw[20:32]


def approval_marker(approval):
    return hashlib.sha256(canonical(approval)).hexdigest().encode("ascii")+b"\n"


def prepare_state(state,approval):
    marker=state/".local-readme"
    artifacts=state/"local-artifacts"
    if os.path.lexists(state/".pipeline-fixture") or os.path.lexists(state/"artifacts"):
        raise ValueError("separate state required")
    if not os.path.lexists(marker):
        if any(state.glob("*.json")) or os.path.lexists(artifacts):
            raise ValueError("separate state required")
        secure_write(marker,approval_marker(approval))
        sync_dir(state)
    if private_read(marker,128)!=approval_marker(approval):
        raise ValueError("approval changed; separate state required")
    artifacts.mkdir(mode=0o700,exist_ok=True)
    safe_directory(artifacts)
    sync_dir(state)
    return artifacts


def validate_result(folder, approval, job, result):
    a=trial_approval(approval,job)
    if (type(result) is not dict or set(result)!={"ok","status","proposal","bundleSha256","prUrl"} or
            result["ok"] is not True or result["status"]!="awaiting_operator_review" or result["prUrl"] is not None):
        raise ValueError("invalid result")
    p=result["proposal"]
    if type(p) is not dict or p.get("jobId")!=job or p.get("repository")!=a["repo"] or p.get("baseSha")!=a["baseSha"]:
        raise ValueError("invalid proposal")
    # Integrity validation only. prepare_trial already verifies actual Git
    # object/tree/diff/README before returning. No publication approval occurs here.
    validate(p,p.get("digest"),registered_repo=a["repo"],actual_base=a["baseSha"],actual_commit=p.get("commitSha"),
             actual_paths=["README.md"],actual_tests=True)
    bundle=private_read(folder/(job+".bundle"),1048576)
    if not bundle or hashlib.sha256(bundle).hexdigest()!=result["bundleSha256"]:
        raise ValueError("bundle changed")
    return a


class LocalJobs(Jobs):
    def __init__(self,state,approval,*,generate,prepare=prepare_trial,timeout=120):
        approved=validate_approval(approval)
        state=safe_directory(state,create=True)
        self.artifacts=prepare_state(state,approved)
        self.generate=generate
        self.prepare=prepare
        super().__init__(state,approved,timeout=timeout,mode=MODE,terminal=TERMINAL,max_jobs=1,accepted_summary=ACCEPTED)
        # No worker threads exist yet. Keep a single lock across lookup and
        # ordinary dispatch, whose original implementation also takes the lock.
        self.lock=threading.RLock()
        self.reconcile()

    def dispatch(self,request):
        if (type(request) is dict and set(request)=={"version","operation"} and
                type(request["version"]) is int and request["version"]==1 and
                request["operation"]=="submit_approved_dev_job"):
            with self.lock:
                if self.jobs:
                    # A prior legacy request may have a different UUID. Never
                    # rerun the approved task or spend model quota twice.
                    job_id=next(iter(self.jobs))
                    response=super().dispatch({"version":1,"operation":"job_status","jobId":job_id})
                else:
                    response=super().dispatch({"version":1,"operation":"submit_dev_job",
                        "repoAlias":self.approval["repoAlias"],"task":self.approval["task"],
                        "requestId":approved_request_id(self.approval)})
        else:
            response=super().dispatch(request)
        if response.get("ok") is True and "capabilities" in response:
            return {**response,"capabilities":[*response["capabilities"],"submit_approved_dev_job"]}
        if response.get("ok") is not True or "job" not in response:
            return response
        job=response["job"]
        if job["status"]!="awaiting_review":
            return response
        try:
            receipt=read_receipt(self.state,self.approval,job["jobId"],lambda:self.artifact(job["jobId"]))
            if receipt is None:
                return response
            return {"version":1,"ok":True,"job":{**job,"status":"published","summary":PUBLISHED,
                       "prUrl":receipt["prUrl"],"repository":receipt["repository"]}}
        except Exception:
            # A damaged receipt is never treated as published or retried.
            return rejected("invalid")

    def artifact(self,job,result=None):
        if not is_id(job):
            raise ValueError("invalid job")
        folder=safe_directory(self.artifacts/job)
        if sorted(p.name for p in folder.iterdir())!=sorted([job+".bundle","approval.json","proposal.json"]):
            raise ValueError("invalid artifact")
        stored=json.loads(private_read(folder/"approval.json",8192))
        if stored!=trial_approval(self.approval,job):
            raise ValueError("approval changed")
        result=json.loads(private_read(folder/"proposal.json",8192))
        validate_result(folder,self.approval,job,result)
        return result

    def remove_artifact(self,job):
        if not is_id(job):
            raise ValueError("invalid job")
        folder=self.artifacts/job
        if os.path.lexists(folder):
            safe_directory(folder)
            shutil.rmtree(folder)
            sync_dir(self.artifacts)

    def reconcile(self):
        for folder in self.artifacts.iterdir():
            if folder.name.startswith(".stage-"):
                safe_directory(folder); shutil.rmtree(folder)
            elif is_id(folder.name) and folder.name in self.jobs:
                if self.jobs[folder.name]["status"]!="awaiting_review":
                    self.remove_artifact(folder.name)
            else:
                raise ValueError("unknown artifact")
        for job,info in self.jobs.items():
            if info["summary"]!=SUMMARIES[info["status"]]:
                raise ValueError("invalid job summary")
            if info["status"]=="awaiting_review":
                self.artifact(job)
        sync_dir(self.artifacts)

    def shutdown(self):
        # Give active Git/model operations bounded time to observe cancellation;
        # do not abandon a live Git subprocess on normal service stop.
        with self.lock:
            for event in self.cancel.values():
                event.set()
            threads=list(self.threads)
        deadline=time.monotonic()+25
        for thread in threads:
            thread.join(max(0,deadline-time.monotonic()))

    def execute(self,job_id,event):
        with self.lock:
            job=self.jobs[job_id]
            job["status"]="running"
            self.save(job)
        deadline=time.monotonic()+self.timeout
        def stopped():
            return event.is_set() or time.monotonic()>=deadline
        status="failed"; diagnostic="internal_error"
        try:
            if stopped():
                raise ValueError("cancelled")
            final=self.artifacts/job_id
            if os.path.lexists(final):
                raise ValueError("artifact exists")
            with tempfile.TemporaryDirectory(prefix=".stage-",dir=self.artifacts) as folder:
                stage=Path(folder)
                approval=trial_approval(self.approval,job_id)
                # prepare_trial uses fixed git + bounded model transport only.
                result=self.prepare(stage,approval,generate=self.generate,cancel=stopped)
                validate_result(stage,self.approval,job_id,result)
                if stopped():
                    raise ValueError("cancelled")
                secure_write(stage/"approval.json",canonical(approval)+b"\n")
                secure_write(stage/"proposal.json",canonical(result)+b"\n")
                sync_dir(stage)
                if sorted(p.name for p in stage.iterdir())!=sorted([job_id+".bundle","approval.json","proposal.json"]):
                    raise ValueError("unexpected artifact")
                if stopped():
                    raise ValueError("cancelled")
                os.rename(stage,final); sync_dir(self.artifacts)
            status="awaiting_review"
        except Exception as error:
            diagnostic=failure_code(error)
        with self.lock:
            if event.is_set():
                status="cancelled"; diagnostic="cancelled"
            elif time.monotonic()>=deadline:
                status="timed_out"; diagnostic="timed_out"
            if status!="awaiting_review":
                try: self.remove_artifact(job_id)
                except Exception: status="failed"; diagnostic="cleanup_failed"
            job["status"],job["summary"]=status,SUMMARIES[status]
            self.save(job)
            self.active=None
            self.cancel.pop(job_id,None)
            if status!="awaiting_review":
                report_failure(diagnostic)


def operator_review(state,approval,job):
    """Read-only local metadata/hash review. Independent remote review is separate."""
    if not is_id(job):
        raise ValueError("invalid job")
    state=safe_directory(state)
    if private_read(state/".local-readme",128)!=approval_marker(approval):
        raise ValueError("approval changed")
    record=json.loads(private_read(state/(job+".json"),8192))
    if (type(record) is not dict or record.get("jobId")!=job or record.get("repoAlias")!=approval["repoAlias"] or
            record.get("status")!="awaiting_review" or record.get("summary")!=AWAITING or record.get("prUrl") is not None):
        raise ValueError("not verified")
    folder=safe_directory(safe_directory(state/"local-artifacts")/job)
    if sorted(p.name for p in folder.iterdir())!=sorted([job+".bundle","approval.json","proposal.json"]):
        raise ValueError("invalid artifact")
    result=json.loads(private_read(folder/"proposal.json",8192))
    a=validate_result(folder,approval,job,result)
    if json.loads(private_read(folder/"approval.json",8192))!=a:
        raise ValueError("approval changed")
    return result


def canonical_pr_url(repo,url):
    if (not isinstance(repo,str) or not re.fullmatch(r"freddiefujiwara/[A-Za-z0-9][A-Za-z0-9_.-]{0,79}",repo) or
            not isinstance(url,str) or not re.fullmatch(r"https://github\.com/"+re.escape(repo)+r"/pull/[1-9][0-9]{0,17}",url)):
        raise ValueError("invalid PR URL")
    return url


def receipt_for(approval,job,result,url):
    p=result["proposal"]
    value={"version":1,"jobId":job,"repository":approval["repo"],"baseSha":approval["baseSha"],
           "commitSha":p["commitSha"],"head":p["head"],"proposalDigest":p["digest"],
           "bundleSha256":result["bundleSha256"],"prUrl":canonical_pr_url(approval["repo"],url)}
    return {**value,"receiptDigest":hashlib.sha256(canonical(value)).hexdigest()}


def read_receipt(state,approval,job,result_loader):
    if not is_id(job):
        raise ValueError("invalid job")
    directory=state/"publications"
    if not os.path.lexists(directory):
        return None
    safe_directory(directory)
    path=directory/(job+".json")
    if not os.path.lexists(path):
        return None
    receipt=json.loads(private_read(path,8192))
    if type(receipt) is not dict or type(receipt.get("version")) is not int:
        raise ValueError("invalid receipt")
    result=result_loader()
    expected=receipt_for(approval,job,result,receipt.get("prUrl"))
    if canonical(receipt)!=canonical(expected):
        raise ValueError("invalid receipt")
    return receipt


def scratch_bundle(state,job,result):
    folder=safe_directory(safe_directory(state/"local-artifacts")/job)
    data=private_read(folder/(job+".bundle"),1048576)
    if not hmac.compare_digest(hashlib.sha256(data).hexdigest(),result["bundleSha256"]):
        raise ValueError("bundle changed")
    return data


def operator_review_diff(state,approval,job,*,review=None):
    """Explicit independent read-only public base fetch and diff check."""
    if review is None:
        from publish_trial import review_trial
        review=review_trial
    result=operator_review(state,approval,job)
    data=scratch_bundle(state,job,result)
    with tempfile.TemporaryDirectory(prefix="faceboard-review-diff-") as folder:
        scratch=Path(folder)
        secure_write(scratch/(job+".bundle"),data)
        return review(scratch,trial_approval(approval,job),result)


def operator_publish(state,approval,job,digest,*,use_existing_gh_auth=False,credential_directory=None,gh_path=None,publish=None):
    """Explicit local operator only. Validate exact digest, lock and persist receipt."""
    if type(use_existing_gh_auth) is not bool or use_existing_gh_auth == (credential_directory is not None):
        raise ValueError("select explicit credential mode")
    if not isinstance(digest,str) or not re.fullmatch(r"[a-f0-9]{64}",digest):
        raise ValueError("approval required")
    if gh_path is not None and not gh_path.is_absolute():
        raise ValueError("absolute gh path required")
    result=operator_review(state,approval,job)
    if not hmac.compare_digest(digest,result["proposal"]["digest"]):
        raise ValueError("approval required")
    directory=state/"publications"
    directory.mkdir(mode=0o700,exist_ok=True)
    safe_directory(directory)
    lock_fd=os.open(state/".publication.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        info=os.fstat(lock_fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink!=1:
            raise ValueError("unsafe lock")
        fcntl.flock(lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        # Re-read the exact durable artifact after acquiring the operator lock.
        result=operator_review(state,approval,job)
        if not hmac.compare_digest(digest,result["proposal"]["digest"]):
            raise ValueError("approval required")
        previous=read_receipt(state,approval,job,lambda:result)
        if previous is not None:
            return previous
        data=scratch_bundle(state,job,result)
        if publish is None:
            from publish_trial import approved_publish
            publish=approved_publish
        with tempfile.TemporaryDirectory(prefix="faceboard-publish-") as folder:
            scratch=Path(folder)
            secure_write(scratch/(job+".bundle"),data)
            if use_existing_gh_auth:
                options={"use_existing_gh_auth":True,"gh_path":gh_path or Path("/usr/bin/gh")}
            else:
                credential_directory=safe_directory(credential_directory)
                token=private_read(credential_directory/"token",512).decode("ascii").strip()
                options={"token":token}
                if gh_path is not None:
                    options["gh_path"]=gh_path
            reply=publish(scratch,trial_approval(approval,job),result,digest,**options)
        if type(reply) is not dict or set(reply)!={"ok","prUrl"} or reply["ok"] is not True:
            raise ValueError("publication unverified")
        receipt=receipt_for(approval,job,result,reply["prUrl"])
        # Recheck local marker/artifact before exposing publication status.
        if canonical(operator_review(state,approval,job))!=canonical(result):
            raise ValueError("artifact changed")
        final=directory/(job+".json")
        if os.path.lexists(final):
            raise ValueError("receipt conflict")
        fd,name=tempfile.mkstemp(prefix=".receipt-",dir=directory)
        try:
            with os.fdopen(fd,"wb") as f:
                f.write(canonical(receipt)+b"\n");f.flush();os.fsync(f.fileno())
            os.replace(name,final)
            sync_dir(directory);sync_dir(state)
        finally:
            Path(name).unlink(missing_ok=True)
        return receipt
    finally:
        os.close(lock_fd)



def main(argv=None):
    argv=sys.argv[1:] if argv is None else argv
    if argv and argv[0] in {"review","review-diff","publish"}:
        command=argv[0]
        parser=argparse.ArgumentParser()
        parser.add_argument("job_id")
        parser.add_argument("--state",required=True,type=Path)
        parser.add_argument("--approval",required=True,type=Path)
        if command=="publish":
            parser.add_argument("--approved-digest",required=True)
            credentials=parser.add_mutually_exclusive_group(required=True)
            credentials.add_argument("--use-existing-gh-auth",action="store_true")
            credentials.add_argument("--credential-directory",type=Path)
            parser.add_argument("--gh-path",type=Path)
        args=parser.parse_args(argv[1:])
        try:
            if os.getuid()==0: raise ValueError("unprivileged required")
            approval=validate_approval(json.loads(private_read(args.approval,8192)))
            if command=="review":
                result=operator_review(args.state,approval,args.job_id)
            elif command=="review-diff":
                result=operator_review_diff(args.state,approval,args.job_id)
            else:
                result=operator_publish(args.state,approval,args.job_id,args.approved_digest,
                                        use_existing_gh_auth=args.use_existing_gh_auth,
                                        credential_directory=args.credential_directory,gh_path=args.gh_path)
                result={"ok":True,"status":"published","repository":result["repository"],
                        "jobId":result["jobId"],"prUrl":result["prUrl"]}
            print(json.dumps(result,separators=(",",":"),ensure_ascii=True))
            return 0
        except Exception:
            print('{"ok":false,"code":"unavailable"}')
            return 1
    parser=argparse.ArgumentParser()
    parser.add_argument("--state",required=True,type=Path)
    parser.add_argument("--approval",required=True,type=Path)
    parser.add_argument("--model-directory",required=True,type=Path)
    parser.add_argument("--use-existing-gemini-key",action="store_true")
    parser.add_argument("--socket",type=Path,default=Path(os.environ.get("XDG_RUNTIME_DIR",f"/run/user/{os.getuid()}"))/SOCKET)
    args=parser.parse_args(argv)
    import fcntl
    lock_fd=None
    jobs=None
    try:
        if os.getuid()==0 or args.socket.name!=SOCKET:
            raise ValueError("unprivileged separate socket required")
        safe_directory(args.state,create=True)
        lock_fd=os.open(args.state/".worker.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        info=os.fstat(lock_fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
            raise ValueError("unsafe lock")
        fcntl.flock(lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        approval=validate_approval(json.loads(private_read(args.approval,8192)))
        generate=model_transport(args.model_directory,use_existing=args.use_existing_gemini_key)
        def stop(*_): raise KeyboardInterrupt
        signal.signal(signal.SIGTERM,stop)
        jobs=LocalJobs(args.state,approval,generate=generate)
        serve(args.socket,jobs)
    except KeyboardInterrupt:
        return 0
    except Exception:
        print("Local README worker unavailable.",file=sys.stderr)
        return 1
    finally:
        if jobs is not None: jobs.shutdown()
        if lock_fd is not None: os.close(lock_fd)
    return 0

if __name__=="__main__":
    sys.exit(main())
