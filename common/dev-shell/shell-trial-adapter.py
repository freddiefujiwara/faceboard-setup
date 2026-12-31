#!/usr/bin/python3 -I
"""Trusted bounded tmpfs candidate verification; no repository script execution."""
import ast, base64, ctypes, errno, json, os, re, socket, stat, subprocess, sys
from pathlib import Path
FIXED={"readme-text":".md","python-syntax":".py","node-syntax":".js","node-module-syntax":".mjs"}
MAX_FILE=16384
PATH_RE=re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}){0,3}",re.ASCII)
def verify_tree(work,files):
    expected_dirs={str(Path(p).parent) for p in files if "/" in p}
    expected_dirs|={str(parent) for p in expected_dirs for parent in Path(p).parents if str(parent)!="."}
    seen=set();seen_dirs=set()
    for root,dirs,names in os.walk(work,followlinks=False):
        for name in dirs:
            path=Path(root)/name;s=path.lstat();rel=str(path.relative_to(work))
            if not stat.S_ISDIR(s.st_mode) or rel not in expected_dirs:raise ValueError
            seen_dirs.add(rel)
        for name in names:
            path=Path(root)/name;s=path.lstat();rel=str(path.relative_to(work))
            if rel not in files or not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_size!=len(files[rel]):raise ValueError
            with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
                if f.read(MAX_FILE+1)!=files[rel]:raise ValueError
            seen.add(rel)
    if seen!=set(files) or seen_dirs!=expected_dirs:raise ValueError
def isolate(names):
    if any(os.stat("/proc/self/ns/"+name).st_ino==names[name] for name in ("user","pid","net")):raise ValueError
    if set(os.environ)-{"HOME","XDG_CONFIG_HOME","PATH","PWD","LANG","TMPDIR","PYTHONDONTWRITEBYTECODE","LC_CTYPE"}:raise ValueError
    if os.environ.get("HOME")!="/home/runner" or os.environ.get("XDG_CONFIG_HOME")!="/home/runner" or Path.cwd()!=Path("/work") or list(Path("/home/runner").iterdir()):raise ValueError
    if any(os.path.lexists(p) for p in ("/etc/passwd","/root","/run","/home/runner/.ssh","/home/runner/.config")):raise ValueError
    if any(not os.statvfs(p).f_flag&os.ST_RDONLY for p in ("/","/usr","/runner/input")):raise ValueError
    if os.statvfs("/work").f_blocks*os.statvfs("/work").f_frsize>2*1024*1024:raise ValueError
    if {name for _,name in socket.if_nameindex()}!={"lo"}:raise ValueError
    status=dict(line.split(":",1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    if any(int(status[k].strip(),16)!=0 for k in ("CapEff","CapPrm","CapAmb")) or status["NoNewPrivs"].strip()!="1":raise ValueError
    libc=ctypes.CDLL(None,use_errno=True)
    if libc.unshare(0x10000000)!=-1 or ctypes.get_errno() not in {errno.EPERM,errno.EACCES,errno.EINVAL,errno.ENOSPC,errno.EUSERS}:raise ValueError

def run_checks(work,files,checks):
    for check in checks:
        p=check["path"]; kind=check["id"]
        if kind not in FIXED or p not in files or not p.endswith(FIXED[kind]):raise ValueError
        raw=files[p]
        if kind=="readme-text":
            if not raw.endswith(b"\n") or any(line.rstrip(b" \t")!=line for line in raw.splitlines()):raise ValueError
        elif kind=="python-syntax":ast.parse(raw.decode("utf-8"),filename="candidate")
        else:
            # Parse stdin, never resolve modules or invoke user code. No Node options/config.
            mode="module" if kind=="node-module-syntax" else "commonjs"
            with open(os.devnull,"wb") as null:
                result=subprocess.run(["/usr/bin/node","--check","--input-type="+mode],input=raw,stdout=null,stderr=null,timeout=5,env={"PATH":"/usr/bin:/bin","HOME":"/home/runner"})
            if result.returncode:raise ValueError

def main():
    try:
        with open("/runner/input","rb") as f:raw=f.read(200000)
        data=json.loads(raw)
        if set(data)!={"version","namespaces","files","checks","maxFileBytes"} or data["version"]!=1 or not 0<data["maxFileBytes"]<=MAX_FILE:raise ValueError
        isolate(data["namespaces"])
        work=Path("/work")
        if list(work.iterdir()):raise ValueError
        files={}
        for p,value in data["files"].items():
            if not PATH_RE.fullmatch(p):raise ValueError
            b=base64.b64decode(value,validate=True)
            if not 0<len(b)<=data["maxFileBytes"]:raise ValueError
            files[p]=b
            dest=work/p;dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open("xb") as f:f.write(b)
        if len(files)>8 or sum(map(len,files.values()))>131072:raise ValueError
        verify_tree(work,files);run_checks(work,files,data["checks"]);verify_tree(work,files)
    except Exception:return 1
    print('{"ok":true}');return 0
if __name__=="__main__":sys.exit(main())
