#!/usr/bin/python3 -I
"""Read-only fixed shell-runner capability probe. Never executes model/user commands."""
import json
import os
import secrets
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"dev-runner"))
from runner import sandbox_command,adapter_copy

BINARIES=("/usr/bin/bwrap","/usr/bin/git","/usr/bin/prlimit","/usr/bin/python3")
MAX_OUTPUT=4096
TIMEOUT=8
ADAPTER_CODES={41:"isolation_input_failed",42:"isolation_namespace_failed",43:"isolation_environment_failed",44:"isolation_private_paths_failed",45:"isolation_mount_failed",46:"isolation_worktree_failed",47:"isolation_network_failed"}
CODES=set(ADAPTER_CODES.values())|{"available","missing_dependencies","namespace_denied","loopback_denied","timeout","isolation_failed","unprivileged_required"}


def apparmor_state():
    try:
        fd=os.open("/proc/sys/kernel/apparmor_restrict_unprivileged_userns",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            value=f.read(16).strip()
        if value==b"1":return "restricted"
        if value==b"0":return "unrestricted"
    except OSError:
        pass
    return "unknown"


def dependency(path):
    try:
        info=os.stat(path)
        return stat.S_ISREG(info.st_mode) and os.access(path,os.X_OK)
    except OSError:
        return False


def host_namespaces():
    return {name:os.stat("/proc/self/ns/"+name).st_ino for name in ("user","pid","net")}


def classify(returncode,stdout,stderr):
    """Only fixed classifications, never forward process text."""
    if returncode==0:
        return "available" if stdout==b'{"ok":true}\n' and not stderr else "isolation_failed"
    if returncode in ADAPTER_CODES and not stdout and not stderr:
        return ADAPTER_CODES[returncode]
    err=stderr.lower()
    if b"bwrap:" in err and (b"rtm_newaddr" in err or (b"loopback" in err and (b"netlink_route" in err or b"operation not permitted" in err or b"failed" in err))):
        return "loopback_denied"
    if b"bwrap:" in err and (b"namespace" in err or b"unshare" in err) and any(x in err for x in (b"denied",b"not permitted",b"failed",b"no permissions")):
        return "namespace_denied"
    return "isolation_failed"


def execute(command,payload,*,timeout=TIMEOUT):
    raw=json.dumps(payload,ensure_ascii=True,separators=(",",":")).encode()
    if len(raw)>4096:return "isolation_failed"
    process=None
    try:
        process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                 env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"},start_new_session=True)
        try:
            process.stdin.write(raw);process.stdin.close()
        except BrokenPipeError:
            pass
        deadline=time.monotonic()+timeout
        out=bytearray();err=bytearray();total=0
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout,selectors.EVENT_READ)
            selector.register(process.stderr,selectors.EVENT_READ)
            while selector.get_map():
                if time.monotonic()>=deadline:return "timeout"
                for key,_ in selector.select(min(.1,max(0,deadline-time.monotonic()))):
                    data=os.read(key.fd,min(1024,MAX_OUTPUT-total+1))
                    if not data:
                        selector.unregister(key.fileobj);continue
                    total+=len(data)
                    if total>MAX_OUTPUT:return "isolation_failed"
                    (out if key.fileobj is process.stdout else err).extend(data)
            while process.poll() is None:
                if time.monotonic()>=deadline:return "timeout"
                time.sleep(.01)
        return classify(process.returncode,bytes(out),bytes(err))
    except (OSError,subprocess.SubprocessError):
        return "isolation_failed"
    finally:
        if process is not None:
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            try:process.wait(timeout=2)
            except subprocess.TimeoutExpired:pass
            for stream in (process.stdin,process.stdout,process.stderr):stream.close()


def run_probe(*,check=dependency,namespace=host_namespaces,run=execute,apparmor=apparmor_state,uid=os.getuid):
    try:state=apparmor()
    except Exception:state="unknown"
    if state not in {"restricted","unrestricted","unknown"}:state="unknown"
    deps={}
    for path in BINARIES:
        try:deps[Path(path).name]=check(path) is True
        except Exception:deps[Path(path).name]=False
    def result(code):
        return {"version":1,"ready":code=="available","code":code,"apparmor":state,"dependencies":deps}
    try:
        if uid()==0:return result("unprivileged_required")
        if not all(deps.values()):return result("missing_dependencies")
        namespaces=namespace()
        with tempfile.TemporaryDirectory(prefix="faceboard-shell-probe-") as folder:
            root=Path(folder)
            work=root/"work";work.mkdir(mode=0o700)
            marker=secrets.token_hex(16)
            (work/"probe-marker").write_text(marker)
            adapter=root/"adapter"
            adapter_copy(Path(__file__).with_name("probe-adapter.py"),adapter)
            code=run(sandbox_command(work,adapter),{"version":1,"namespaces":namespaces,"marker":marker})
        return result(code if code in CODES else "isolation_failed")
    except Exception:
        return result("isolation_failed")


def main():
    if len(sys.argv)!=1:
        print('{"version":1,"ready":false,"code":"isolation_failed","apparmor":"unknown","dependencies":{"bwrap":false,"git":false,"prlimit":false,"python3":false}}')
        return 2
    result=run_probe()
    print(json.dumps(result,separators=(",",":")))
    return 0 if result["ready"] else 1


if __name__=="__main__":
    sys.exit(main())
