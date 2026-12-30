#!/usr/bin/env python3
"""Use the system titlebar for the managed Chromium profile only.

Run while the browser is stopped. Preserve all other preference keys.
"""
import argparse
import json
import os
from pathlib import Path
import stat
import socket
import tempfile

def system_frame(data):
    if not isinstance(data,dict):
        raise ValueError("invalid Chromium preferences")
    browser=data.setdefault("browser",{})
    if not isinstance(browser,dict):
        raise ValueError("invalid Chromium browser preferences")
    browser["custom_chrome_frame"]=False
    return data

def manual_home(data):
    if not isinstance(data,dict): raise ValueError("invalid Chromium preferences")
    browser=data.setdefault("browser",{})
    if not isinstance(browser,dict): raise ValueError("invalid Chromium browser preferences")
    browser["show_home_button"]=True
    data["homepage"]="http://127.0.0.1:2525/"
    data["homepage_is_newtabpage"]=False
    return data

def lock_is_live(lock):
    if not os.path.lexists(lock): return False
    if not lock.is_symlink(): return True
    name,sep,pid=os.readlink(lock).rpartition("-")
    if not sep or name!=socket.gethostname() or not pid.isdecimal() or int(pid)<=0:
        return True
    try:
        os.kill(int(pid),0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True

def apply(path, home=False):
    if not path.is_file() or path.is_symlink():
        raise ValueError("regular Preferences file required")
    profile=path.parent.parent
    if lock_is_live(profile/"SingletonLock"):
        raise ValueError("stop Chromium before changing its preferences")
    content=(manual_home if home else system_frame)(json.loads(path.read_text()))
    mode=stat.S_IMODE(path.stat().st_mode)
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            os.fchmod(f.fileno(),mode)
            json.dump(content,f,ensure_ascii=False,separators=(",",":"))
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preferences",type=Path)
    parser.add_argument("--home",action="store_true",help="set the manual browser home and show its button")
    args=parser.parse_args()
    apply(args.preferences,args.home)
