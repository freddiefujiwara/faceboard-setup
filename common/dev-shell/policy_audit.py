#!/usr/bin/python3 -I
"""Read-only fixed Ubuntu Bubblewrap/AppArmor policy metadata, no changes."""
import errno
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

PACKAGES=("bubblewrap","apparmor","apparmor-profiles")
PROFILE_PATHS={
 "packaged":Path("/usr/share/apparmor/extra-profiles/bwrap-userns-restrict"),
 "installed":Path("/etc/apparmor.d/bwrap-userns-restrict"),
 "localBwrap":Path("/etc/apparmor.d/local/bwrap-userns-restrict"),
 "localPayload":Path("/etc/apparmor.d/local/unpriv_bwrap")
}
BWRAP=Path("/usr/bin/bwrap")
LOADED=Path("/sys/kernel/security/apparmor/profiles")
VALID_MODES={"enforce","complain","kill","unconfined","prompt"}


def metadata(path,limit,*,owner=0):
    result={"state":"unknown","rootOwned":None,"safeMode":None,"setuid":None,"sha256":None}
    try:
        info=path.lstat()
    except FileNotFoundError:
        return {**result,"state":"missing"}
    except OSError:
        return result
    result.update(rootOwned=info.st_uid==owner,safeMode=not bool(info.st_mode&0o022),setuid=bool(info.st_mode&stat.S_ISUID))
    if not stat.S_ISREG(info.st_mode) or not result["rootOwned"] or not result["safeMode"] or not 0<=info.st_size<=limit:
        return {**result,"state":"unsafe"}
    # No symlink follow, no arbitrary path, no raw file bytes in result.
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            current=os.fstat(f.fileno())
            if (current.st_dev,current.st_ino)!=(info.st_dev,info.st_ino) or not stat.S_ISREG(current.st_mode) or current.st_uid!=owner or current.st_mode&0o022:
                return {**result,"state":"unsafe"}
            digest=hashlib.sha256(); remaining=limit+1
            while remaining:
                block=f.read(min(65536,remaining))
                if not block:break
                digest.update(block);remaining-=len(block)
            if not remaining:
                return {**result,"state":"unsafe"}
            after=os.fstat(f.fileno())
            if (current.st_size,current.st_mtime_ns,current.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                return {**result,"state":"unknown"}
        return {**result,"state":"present","sha256":digest.hexdigest()}
    except OSError:
        return result


def capabilities(path):
    try:
        value=os.getxattr(path,"security.capability",follow_symlinks=False)
        return "present" if value else "absent"
    except OSError as e:
        if e.errno in (errno.ENODATA,getattr(errno,"ENOATTR",errno.ENODATA)):
            return "absent"
        return "unknown"


def small_read(path,limit):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        data=f.read(limit+1)
    if len(data)>limit:
        raise ValueError("limit")
    return data


def loaded_profiles(read=small_read):
    result={"bwrap":"unknown","unpriv_bwrap":"unknown"}
    try:
        raw=read(LOADED,262144)
        if not raw.endswith(b"\n") and raw:
            return result
        for name in result:
            matches=[]
            for line in raw.splitlines():
                m=re.fullmatch(name.encode()+rb" \(([a-z]+)\)",line)
                if m:matches.append(m[1].decode("ascii"))
            if len(matches)==1 and matches[0] in VALID_MODES:
                result[name]=matches[0]
            elif not matches:
                result[name]="absent"
        return result
    except Exception:
        # securityfs often requires elevated privilege. Do not request it.
        return result


def toggle(path,*,on,off,read=small_read):
    try:
        value=read(path,16).strip()
        if value==on:return "enabled"
        if value==off:return "disabled"
    except Exception:pass
    return "unknown"


def package(name,run=subprocess.run):
    if name not in PACKAGES:
        return {"state":"unknown","version":None}
    try:
        response=run(["/usr/bin/dpkg-query","-W","-f=${db:Status-Status}\t${Version}\n",name],
                     env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"},stdin=subprocess.DEVNULL,
                     stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=3)
        if response.returncode==1 and not response.stdout:
            return {"state":"missing","version":None}
        if response.returncode:raise ValueError
        match=re.fullmatch(rb"installed\t([0-9][A-Za-z0-9.+:~_\-]{0,127})\n",response.stdout)
        if match:return {"state":"installed","version":match[1].decode("ascii")}
        return {"state":"unknown","version":None}
    except Exception:
        return {"state":"unknown","version":None}


def audit(*,filemeta=metadata,cap=capabilities,read=small_read,pkg=package):
    # Read-only hint, not a guarantee that policy is effective or sufficient.
    binary=filemeta(BWRAP,32*1024*1024)
    binary["fileCapabilities"]=cap(BWRAP) if binary["state"]=="present" else "unknown"
    profiles={name:filemeta(path,131072) for name,path in PROFILE_PATHS.items()}
    a,b=profiles["packaged"],profiles["installed"]
    same="unknown"
    if a["state"]==b["state"]=="present" and a["sha256"] and b["sha256"]:
        same="identical" if a["sha256"]==b["sha256"] else "different"
    return {"version":1,"bwrap":binary,
            "kernel":{"apparmor":toggle(Path("/sys/module/apparmor/parameters/enabled"),on=b"Y",off=b"N",read=read),
                      "restrictUnprivilegedUserns":toggle(Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns"),on=b"1",off=b"0",read=read)},
            "packages":{name:pkg(name) for name in PACKAGES},
            "profiles":profiles,"profileMatch":same,"loaded":loaded_profiles(read)}


def main():
    if len(sys.argv)!=1:
        return 2
    print(json.dumps(audit(),separators=(",",":"),sort_keys=True))
    return 0


if __name__=="__main__":
    sys.exit(main())
