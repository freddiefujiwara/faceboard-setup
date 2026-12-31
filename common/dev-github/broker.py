"""Unwired trusted GitHub publication scaffold. Never called by a model or worker."""
import json
import os
import pwd
import re
import subprocess
import selectors
import signal
import stat
import time
import tempfile
from pathlib import Path
from urllib.parse import quote

OWNER="freddiefujiwara"
REPO=re.compile(r"freddiefujiwara/[A-Za-z0-9][A-Za-z0-9_.-]{0,79}",re.ASCII)
SHA=re.compile(r"[0-9a-f]{40}",re.ASCII)
BRANCH=re.compile(r"faceboard-job-[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}",re.ASCII)
LIMIT=32768

class BrokerError(Exception):pass

def run_fixed(argv,env,cwd):
    p=None
    try:
        p=subprocess.Popen(argv,env=env,cwd=cwd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
        deadline=time.monotonic()+20;stdout=bytearray();size=0
        with selectors.DefaultSelector() as sel:
            for stream in (p.stdout,p.stderr):sel.register(stream,selectors.EVENT_READ)
            while sel.get_map():
                if time.monotonic()>=deadline:raise BrokerError("operation_failed")
                for key,_ in sel.select(.1):
                    data=os.read(key.fd,min(4096,LIMIT-size+1))
                    if not data:sel.unregister(key.fileobj);continue
                    size+=len(data)
                    if size>LIMIT:raise BrokerError("operation_failed")
                    if key.fileobj is p.stdout:stdout.extend(data)
        remaining=deadline-time.monotonic()
        if remaining<=0 or p.wait(timeout=remaining):raise BrokerError("operation_failed")
        return bytes(stdout)
    except Exception:
        raise BrokerError("operation_failed") from None
    finally:
        if p is not None:
            if p.poll() is None:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            p.wait(timeout=2)
            p.stdout.close();p.stderr.close()

def trusted_gh(path):
    """Explicit operator-selected absolute executable; no PATH lookup or symlinks."""
    candidate=Path(path)
    if not candidate.is_absolute() or ".." in candidate.parts or candidate.name!="gh":
        raise BrokerError("unsafe_gh")
    try:
        for item in (candidate,*candidate.parents):
            st=item.lstat()
            if st.st_uid not in (0,os.getuid()) or stat.S_ISLNK(st.st_mode):
                raise BrokerError("unsafe_gh")
            if item==candidate:
                if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o022 or not os.access(item,os.X_OK):
                    raise BrokerError("unsafe_gh")
            elif not stat.S_ISDIR(st.st_mode) or (st.st_mode&0o022 and not (st.st_uid==0 and st.st_mode&stat.S_ISVTX)):
                raise BrokerError("unsafe_gh")
    except OSError:
        raise BrokerError("unsafe_gh") from None
    return str(candidate)

def existing_gh_token(gh, *, execute=run_fixed):
    """Opt-in, fixed account/host only; no inherited token, no persistent copy."""
    home=Path(pwd.getpwuid(os.getuid()).pw_dir)
    env={"HOME":str(home),"XDG_CONFIG_HOME":str(home/".config"),"PATH":"/usr/bin:/bin",
         "LANG":"C.UTF-8","GH_HOST":"github.com","GH_PROMPT_DISABLED":"1"}
    try:
        token=execute([gh,"auth","token","--hostname","github.com","--user",OWNER,"--no-refresh"],env,home).decode("ascii").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,256}",token):
            raise BrokerError("invalid_credential")
        return token
    except Exception:
        raise BrokerError("invalid_credential") from None

def confirm_pr(receipt, repo, branch, commit, base_sha):
    if type(receipt) is not dict or receipt.get("state")!="open":
        raise BrokerError("invalid_pr")
    head=receipt.get("head",{});base=receipt.get("base",{})
    url=receipt.get("html_url")
    if (head.get("ref")!=branch or head.get("sha")!=commit or
        head.get("repo",{}).get("full_name")!=repo or base.get("ref")!="main" or
        base.get("repo",{}).get("full_name")!=repo or base.get("sha")!=base_sha or not isinstance(url,str) or
        re.fullmatch("https://github.com/"+re.escape(repo)+r"/pull/[1-9][0-9]*",url) is None):
        raise BrokerError("invalid_pr")
    return url

class GitHubTransport:
    """Only trusted operator code constructs this with an explicitly authorized token.
    This module has no CLI, environment token search, or automatic invocation."""
    def __init__(self, repo, token, home, *, execute=run_fixed, gh="/usr/bin/gh"):
        if not isinstance(repo,str) or not REPO.fullmatch(repo):
            raise BrokerError("invalid_repo")
        if not isinstance(token,str) or re.fullmatch(r"[A-Za-z0-9_-]{16,256}",token) is None:
            raise BrokerError("invalid_credential")
        self.home=Path(home); st=self.home.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
            raise BrokerError("unsafe_home")
        self.repo=repo;self._token=token;self.execute=execute;self.gh=gh

    def _env(self):
        return {"HOME":str(self.home),"XDG_CONFIG_HOME":str(self.home),"PATH":"/usr/bin:/bin",
                "LANG":"C.UTF-8","GH_TOKEN":self._token,"GH_HOST":"github.com","GH_PROMPT_DISABLED":"1",
                "GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":"/dev/null","GIT_TERMINAL_PROMPT":"0"}

    def _api(self,method,path,*fields):
        argv=[self.gh,"api","--hostname","github.com","--method",method,path]
        for name,value in fields:argv.extend(["-f",name+"="+value])
        try:return json.loads(self.execute(argv,self._env(),self.home))
        except Exception:raise BrokerError("operation_failed") from None

    def remote_base(self):
        p=self._api("GET","repos/"+self.repo+"/git/ref/heads/main")
        sha=p.get("object",{}).get("sha")
        if p.get("ref")!="refs/heads/main" or not isinstance(sha,str) or not SHA.fullmatch(sha):
            raise BrokerError("invalid_ref")
        return sha

    def branch_lookup(self,branch):
        if not BRANCH.fullmatch(branch):
            raise BrokerError("invalid_branch")
        # Matching refs returns an empty array when absent; never interpret an
        # auth or network failure as nonexistence.
        rows=self._api("GET","repos/"+self.repo+"/git/matching-refs/heads/"+quote(branch,safe=""))
        if type(rows) is not list:raise BrokerError("invalid_ref")
        matches=[x for x in rows if type(x) is dict and x.get("ref")=="refs/heads/"+branch]
        if not matches:return None
        if len(matches)!=1:raise BrokerError("invalid_ref")
        sha=matches[0].get("object",{}).get("sha")
        if not isinstance(sha,str) or not SHA.fullmatch(sha):raise BrokerError("invalid_ref")
        return sha

    def push(self,checkout,branch,commit):
        if not BRANCH.fullmatch(branch) or not SHA.fullmatch(commit):raise BrokerError("invalid_ref")
        # Temporary trusted askpass accesses only this broker token. It is
        # never mounted into or called by the development sandbox.
        with tempfile.TemporaryDirectory(prefix="askpass-",dir=self.home) as folder:
            helper=Path(folder)/"askpass"
            helper.write_text('#!/usr/bin/python3\nimport os,sys\nprint("x-access-token" if "Username" in sys.argv[1] else os.environ["FACEBOARD_BROKER_TOKEN"])\n')
            helper.chmod(0o700)
            env=self._env();env.pop("GH_TOKEN")
            env.update(GIT_ASKPASS=str(helper),FACEBOARD_BROKER_TOKEN=self._token,GIT_ALLOW_PROTOCOL="https")
            self.execute(["/usr/bin/git","-c","core.hooksPath=/dev/null","-c","credential.helper=","push","--porcelain","--force-with-lease=refs/heads/"+branch+":",
                          "https://github.com/"+self.repo+".git",commit+":refs/heads/"+branch],env,checkout)

    def open_or_find_pr(self,branch,commit,base_sha):
        if not BRANCH.fullmatch(branch) or not SHA.fullmatch(commit):raise BrokerError("invalid_ref")
        path="repos/"+self.repo+"/pulls"
        rows=self._api("GET",path,("state","open"),("head",OWNER+":"+branch),("base","main"))
        if type(rows) is not list or len(rows)>1:raise BrokerError("invalid_pr")
        if rows:return confirm_pr(rows[0],self.repo,branch,commit,base_sha)
        receipt=self._api("POST",path,("title","Faceboard approved development job"),("body","Prepared by the approved development broker. Review before merging."),("head",branch),("base","main"))
        return confirm_pr(receipt,self.repo,branch,commit,base_sha)

def publish_verified(*, proposed, approved_digest, registered_repo, inspect, validate, transport, checkout):
    """inspect must be the trusted independent local Git verifier.
    The operator must supply exact digest approval; no model controls this.
    """
    if type(proposed) is not dict or proposed.get("repository")!=registered_repo or transport.repo!=registered_repo:
        raise BrokerError("not_approved")
    if not REPO.fullmatch(registered_repo) or not BRANCH.fullmatch(proposed.get("head","")):
        raise BrokerError("invalid_ref")
    # Independent actual state; no repository checkout content is a source of approval.
    actual=inspect(checkout)
    validate(proposed,approved_digest,registered_repo=registered_repo,actual_base=actual["base"],
             actual_commit=actual["commit"],actual_paths=actual["paths"],actual_tests=actual["tests"])
    branch=proposed["head"];commit=actual["commit"]
    if transport.remote_base()!=actual["base"]:raise BrokerError("stale_base")
    prior=transport.branch_lookup(branch)
    if prior is not None and prior!=commit:raise BrokerError("branch_conflict")
    if prior is None:transport.push(checkout,branch,commit)
    if transport.branch_lookup(branch)!=commit:raise BrokerError("push_unverified")
    if transport.remote_base()!=actual["base"]:raise BrokerError("stale_base")
    return {"ok":True,"prUrl":transport.open_or_find_pr(branch,commit,actual["base"])}
