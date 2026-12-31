#!/usr/bin/python3 -I
"""Offline operator-approved candidate checks; no arbitrary commands or publication."""
import argparse, base64, hashlib, json, os, re, stat, sys, tempfile, time
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"dev-shell"),str(ROOT/"dev-runner"),str(ROOT/"dev-trial")]
from runner import sandbox_command, adapter_copy, read_file
from trial import git, private_dir, exact, REPO, SHA
from run_trial import private_read
from probe import host_namespaces, run_probe, execute, dependency

MAX_FILE=16384
MAX_TOTAL=131072
IDS={"readme-text":".md","python-syntax":".py","node-syntax":".js","node-module-syntax":".mjs"}
PATH_RE=re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}){0,3}",re.ASCII)
DIGEST=re.compile(r"[0-9a-f]{64}",re.ASCII)

def digest(data):return hashlib.sha256(data).hexdigest()
def canonical(value):return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
def path_ok(p):return isinstance(p,str) and PATH_RE.fullmatch(p) and not any(x in {".git","node_modules","__pycache__"} for x in p.split("/")) and not any(x.lower() in {"credentials","secrets","api-key"} for x in p.split("/"))
def text_bytes(x,limit):
    if not isinstance(x,str):raise ValueError("invalid_text")
    raw=x.encode("utf-8")
    if not raw or len(raw)>limit or "\0" in x or "\r" in x or any(ord(c)<32 and c not in "\t\n" for c in x):
        raise ValueError("invalid_text")
    return raw

def approve(a,c):
    if not exact(a,{"version","repo","baseSha","allowPublicSource","maxFileBytes","files","changes","checks"}) or type(a["version"]) is not int or a["version"]!=1 or not isinstance(a["repo"],str) or not REPO.fullmatch(a["repo"]) or not isinstance(a["baseSha"],str) or not SHA.fullmatch(a["baseSha"]) or a["allowPublicSource"] is not True or type(a["maxFileBytes"]) is not int or not 0<a["maxFileBytes"]<=MAX_FILE:
        raise ValueError("not_approved")
    files=a["files"]; changes=a["changes"]; checks=a["checks"]
    if not isinstance(files,list) or not 0<len(files)<=8 or any(not path_ok(p) for p in files) or sorted(set(files))!=files or any(q.startswith(p+"/") for p in files for q in files):
        raise ValueError("invalid_paths")
    if type(changes) is not dict or not changes or not set(changes)<=set(files) or any(not isinstance(v,str) or not DIGEST.fullmatch(v) for v in changes.values()):
        raise ValueError("invalid_changes")
    if type(checks) is not list or not 0<len(checks)<=8 or any(not exact(t,{"id","path"}) or not isinstance(t["id"],str) or t["id"] not in IDS or t["path"] not in files or not t["path"].endswith(IDS[t["id"]]) for t in checks) or len({(t["id"],t["path"]) for t in checks})!=len(checks) or {t["path"] for t in checks}!=set(files):
        raise ValueError("invalid_checks")
    if not exact(c,{"version","files"}) or type(c["version"]) is not int or c["version"]!=1 or type(c["files"]) is not dict or set(c["files"])!=set(changes):
        raise ValueError("invalid_candidate")
    values={p:text_bytes(v,a["maxFileBytes"]) for p,v in c["files"].items()}
    if any(digest(values[p])!=changes[p] for p in changes):raise ValueError("invalid_candidate")
    return a,values

def local_base(source,a,home):
    # Source must be a private, explicitly operator-prepared bare public mirror.
    # No network, checkout, submodules, hooks or repository command execution.
    if not source.is_absolute() or ".." in source.parts:raise ValueError("unsafe_source")
    for path in [source,*source.parents]:
        if not stat.S_ISDIR(path.lstat().st_mode):raise ValueError("unsafe_source")
    private_dir(source)
    for name in ("config","HEAD"):
        read_file(source/name,MAX_FILE)
    if (source/"objects"/"info"/"alternates").exists() or (source/"objects"/"info"/"http-alternates").exists():
        raise ValueError("source_alternates_denied")
    config=read_file(source/"config",MAX_FILE).decode("ascii")
    # Only standard freshly initialized bare repository config. No include, remote,
    # filter, hook, helper, alternate settings or promisor lazy fetch accepted.
    if not re.fullmatch(r"\[core\]\n\s*repositoryformatversion\s*=\s*0\n\s*filemode\s*=\s*(?:true|false)\n\s*bare\s*=\s*true\n",config):
        raise ValueError("source_config_denied")
    # Reject linked object tree, including symlinks/alternates/replacement refs.
    count=0;size=0;pending=[source];deadline=time.monotonic()+5
    while pending:
        root=pending.pop()
        with os.scandir(root) as entries:
            for entry in entries:
                s=entry.stat(follow_symlinks=False);count+=1
                size+=s.st_size if stat.S_ISREG(s.st_mode) else 0
                if count>4096 or size>64*1024*1024 or time.monotonic()>deadline:raise ValueError("source_size")
                if s.st_uid!=os.getuid() or s.st_mode&0o022:raise ValueError("unsafe_source")
                if stat.S_ISDIR(s.st_mode):pending.append(Path(entry.path))
                elif not stat.S_ISREG(s.st_mode) or s.st_nlink!=1:raise ValueError("unsafe_source")
    git_deadline=time.monotonic()+30
    def call(*args):
        if time.monotonic()>=git_deadline:raise ValueError("source_size")
        return git(source,home,"--git-dir="+str(source),"--no-replace-objects",*args,cancel=lambda:time.monotonic()>=git_deadline)
    # Literal SHA is required to be a commit, not a tag or symbolic ref.
    if call("cat-file","-t",a["baseSha"])!=b"commit\n":raise ValueError("base_commit_required")
    result={}
    for path in a["files"]:
        line=call("ls-tree","-z",a["baseSha"],"--",path)
        info=re.fullmatch(rb"100(?:644|755) blob ([0-9a-f]{40})\t"+re.escape(path.encode())+rb"\x00",line)
        if not info:raise ValueError("invalid_source_file")
        blob=info[1].decode()
        if not 0<int(call("cat-file","-s",blob))<=a["maxFileBytes"]:raise ValueError("source_size")
        raw=call("cat-file","blob",blob)
        if text_bytes(raw.decode("utf-8"),a["maxFileBytes"])!=raw:raise ValueError("invalid_source_file")
        result[path]=raw
    if sum(map(len,result.values()))>MAX_TOTAL:raise ValueError("source_size")
    return result

def strict_command(root,adapter,manifest):
    command=sandbox_command(root,adapter)
    # Existing layout reused, but never bind a writable host directory.
    offset=command.index("--bind")
    if command[offset:offset+3]!=["--bind",str(root),"/work"]:raise ValueError("invalid_sandbox")
    command[offset:offset+3]=["--size",str(2*1024*1024),"--tmpfs","/work","--ro-bind",str(manifest),"/runner/input"]
    offset=command.index("--unshare-all")+1
    command[offset:offset]=["--unshare-user","--disable-userns","--assert-userns-disabled"]
    return command

def apply(a,values,source,*,probe=run_probe,run=execute):
    if os.getuid()==0:raise ValueError("unprivileged_required")
    if probe().get("ready") is not True:raise ValueError("isolation_unavailable")
    if any(t["id"].startswith("node-") for t in a["checks"]) and not dependency("/usr/bin/node"):raise ValueError("node_unavailable")
    with tempfile.TemporaryDirectory(prefix="faceboard-shell-trial-") as folder:
        root=Path(folder); home=root/"home";home.mkdir(mode=0o700)
        base=local_base(source,a,home)
        if any(values[p]==base[p] for p in values):raise ValueError("no_change")
        final={**base,**values}
        manifest=root/"manifest.json"
        payload={"version":1,"namespaces":host_namespaces(),"files":{p:base64.b64encode(v).decode() for p,v in final.items()},"checks":a["checks"],"maxFileBytes":a["maxFileBytes"]}
        manifest.write_bytes(canonical(payload));manifest.chmod(0o400)
        adapter=root/"adapter";adapter_copy(Path(__file__).with_name("shell-trial-adapter.py"),adapter)
        code=run(strict_command(root,adapter,manifest),{},timeout=30)
        if code!="available":raise ValueError("sandbox_checks_failed")
        proof={"version":1,"repository":a["repo"],"baseSha":a["baseSha"],"changedPaths":sorted(values),"before":{p:digest(base[p]) for p in a["files"]},"after":{p:digest(final[p]) for p in a["files"]},"checks":a["checks"]}
        return {"ok":True,"status":"verified","baseSha":a["baseSha"],"changedPaths":sorted(values),"checks":a["checks"],"proposalDigest":digest(canonical(proof))}

def main():
    p=argparse.ArgumentParser();p.add_argument("--approval",type=Path,required=True);p.add_argument("--candidate",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--apply",action="store_true");args=p.parse_args()
    stage="approval_invalid"
    try:
        if os.getuid()==0:raise ValueError("unprivileged_required")
        a,c=approve(json.loads(private_read(args.approval,16384)),json.loads(private_read(args.candidate,MAX_TOTAL*6)))
        stage="source_invalid"
        result=apply(a,c,args.source.absolute()) if args.apply else {"ok":True,"status":"dry_run"}
    except Exception as error:
        mapping={"unprivileged_required":"unprivileged_required","invalid_candidate":"candidate_invalid","invalid_text":"candidate_invalid","isolation_unavailable":"isolation_unavailable","node_unavailable":"runtime_unavailable","sandbox_checks_failed":"sandbox_checks_failed","no_change":"candidate_invalid"}
        # Only fixed known messages are mapped; all other exception data is dropped.
        code=mapping.get(error.args[0],stage) if isinstance(error,ValueError) and len(error.args)==1 and isinstance(error.args[0],str) else stage
        print(json.dumps({"ok":False,"code":code},separators=(",",":")));return 1
    print(json.dumps(result,separators=(",",":")));return 0
if __name__=="__main__":sys.exit(main())
