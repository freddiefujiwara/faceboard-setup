#!/usr/bin/env python3
"""Use the system titlebar for the managed Chromium profile only.

Run while the browser is stopped. Preserve all other preference keys.
"""
import argparse
import json
import os
from pathlib import Path
import stat
import tempfile

def system_frame(data):
    if not isinstance(data,dict):
        raise ValueError("invalid Chromium preferences")
    browser=data.setdefault("browser",{})
    if not isinstance(browser,dict):
        raise ValueError("invalid Chromium browser preferences")
    browser["custom_chrome_frame"]=False
    return data

def apply(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError("regular Preferences file required")
    profile=path.parent.parent
    if os.path.lexists(profile/"SingletonLock"):
        raise ValueError("stop Chromium before changing its preferences")
    content=system_frame(json.loads(path.read_text()))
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
    args=parser.parse_args()
    apply(args.preferences)
