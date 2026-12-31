#!/usr/bin/python3 -I
"""Fixed synthetic namespace/isolation verification. No network connection or host writes."""
import json
import os
import socket
import stat
import sys
from pathlib import Path

stage=41
try:
    raw=sys.stdin.buffer.read(4097)
    if len(raw)>4096:
        raise ValueError
    data=json.loads(raw)
    if type(data) is not dict or set(data)!={"version","namespaces","marker"} or type(data["version"]) is not int or data["version"]!=1:
        raise ValueError
    names=data["namespaces"]
    if type(names) is not dict or set(names)!={"user","pid","net"} or any(type(x) is not int or x<=0 for x in names.values()):
        raise ValueError
    stage=42
    # Actual Linux user/PID/network namespaces must differ from the host.
    for name in ("user","pid","net"):
        if os.stat("/proc/self/ns/"+name).st_ino==names[name]:
            raise ValueError
    stage=43
    if os.environ.get("HOME")!="/home/runner" or os.environ.get("XDG_CONFIG_HOME")!="/home/runner" or os.environ.get("PWD")!="/work":
        raise ValueError
    if set(os.environ)-{"HOME","XDG_CONFIG_HOME","PATH","PWD","LANG","TMPDIR","PYTHONDONTWRITEBYTECODE","LC_CTYPE"}:
        raise ValueError
    stage=44
    if sorted(p.name for p in Path("/home").iterdir())!=["runner"] or list(Path("/home/runner").iterdir()):
        raise ValueError
    # Use metadata only; never read these possible host credential locations.
    for path in ("/etc/passwd","/root","/run","/home/runner/.ssh","/home/runner/.config"):
        if os.path.lexists(path):
            raise ValueError
    stage=45
    for path in ("/","/usr"):
        if not os.statvfs(path).f_flag & os.ST_RDONLY:
            raise ValueError
    stage=46
    if Path.cwd()!=Path("/work") or sorted(p.name for p in Path("/work").iterdir())!=["probe-marker"]:
        raise ValueError
    marker=Path("/work/probe-marker")
    if not stat.S_ISREG(marker.lstat().st_mode) or marker.read_text()!=data["marker"]:
        raise ValueError
    stage=47
    # Inspect interface names without connecting to any address/service.
    interfaces={name for _,name in socket.if_nameindex()}
    if not interfaces or not interfaces<={"lo"}:
        raise ValueError
except Exception:
    sys.exit(stage)
sys.stdout.write('{"ok":true}\n')
