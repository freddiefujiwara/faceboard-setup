#!/usr/bin/python3 -I
"""Disposable CI-only payload assertion under the reviewed distro profile."""
import ctypes
import errno
import json
import os
import socket
import sys
from pathlib import Path

try:
    data=json.loads(sys.stdin.buffer.read(4097))
    if type(data) is not dict or set(data)!={"version","namespaces","marker"} or data["version"]!=1:
        raise ValueError
    for name in ("user","pid","net"):
        if os.stat("/proc/self/ns/"+name).st_ino==data["namespaces"][name]:
            raise ValueError
    if Path.cwd()!=Path("/work") or Path("/work/probe-marker").read_text()!=data["marker"]:
        raise ValueError
    if os.environ.get("HOME")!="/home/runner" or list(Path("/home/runner").iterdir()):
        raise ValueError
    if any(os.path.lexists(path) for path in ("/etc/passwd","/root","/run")):
        raise ValueError
    if not all(os.statvfs(path).f_flag&os.ST_RDONLY for path in ("/","/usr")):
        raise ValueError
    if {name for _,name in socket.if_nameindex()}!={"lo"}:
        raise ValueError
    # Only compare fixed profile names/mode; never emit raw process label.
    label=Path("/proc/self/attr/current").read_text().strip()
    if label not in ("bwrap//&unpriv_bwrap (enforce)","unpriv_bwrap//&bwrap (enforce)"):
        raise ValueError
    fields={}
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(("CapEff:","CapPrm:","CapAmb:","NoNewPrivs:")):
            key,value=line.split(":",1);fields[key]=value.strip()
    if set(fields)!={"CapEff","CapPrm","CapAmb","NoNewPrivs"} or fields["NoNewPrivs"]!="1" or any(int(fields[k],16)!=0 for k in ("CapEff","CapPrm","CapAmb")):
        raise ValueError
    # Safe negative test only AFTER confirming actual isolated namespaces,
    # profile stack and zero capabilities. Never attempt namespace creation on host.
    libc=ctypes.CDLL(None,use_errno=True)
    rc=libc.unshare(0x10000000) # CLONE_NEWUSER; must be denied inside sandbox
    if rc==0 or ctypes.get_errno() not in (errno.EPERM,errno.EACCES,errno.EINVAL,errno.ENOSPC,errno.EUSERS):
        raise ValueError
except Exception:
    sys.exit(42)
sys.stdout.write('{"ok":true}\n')
