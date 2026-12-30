#!/usr/bin/env python3
"""Surface-only input-focus watcher; does not read or log typed text."""
import json
import os
from pathlib import Path
import re
import subprocess
import time

def focused(debug_info):
    return bool(re.search(r"\bfocus:1\b",debug_info))

def read_focus():
    try:
        result=subprocess.run(["gdbus","call","--session","--dest","org.fcitx.Fcitx5",
            "--object-path","/controller","--method","org.fcitx.Fcitx.Controller1.DebugInfo"],
            capture_output=True,text=True,timeout=1,check=True)
        return focused(result.stdout)
    except (OSError,subprocess.SubprocessError):
        return None

class Policy:
    def __init__(self):
        self.blur=None
        self.visible=None
    def decide(self, focus, override, now):
        if override=="show":
            self.blur=None
            return True,False
        if focus is None:
            return (False if override=="hide" else None),False
        if focus:
            self.blur=None
            return override!="hide",False
        if self.blur is None:
            self.blur=now
        if now-self.blur>=1:
            return False,override=="hide"
        return (False if override=="hide" else None),False

def main():
    mode=Path(os.environ.get("XDG_CONFIG_HOME",Path.home()/".config"))/"faceboard/kiosk-mode.json"
    marker=Path(os.environ["XDG_RUNTIME_DIR"])/"faceboard-osk-manual-mode"
    policy=Policy()
    keyboard=mode.with_name("keyboard-mode.json")
    while True:
        try:
            manual=json.loads(mode.read_text()).get("kiosk") is False
        except (OSError,ValueError,AttributeError):
            manual=False
        try:
            disabled=json.loads(keyboard.read_text()).get("layout")=="none"
        except (OSError,ValueError,AttributeError):
            disabled=False
        if not manual or disabled:
            policy=Policy()
            marker.unlink(missing_ok=True)
            time.sleep(.5)
            continue
        try:
            override=marker.read_text().strip() if marker.exists() else ""
        except OSError:
            override=""
        focus=read_focus()
        wanted,clear=policy.decide(focus,override,time.monotonic())
        if clear:
            marker.unlink(missing_ok=True)
        if wanted is not None and wanted!=policy.visible:
            status=subprocess.run(["/usr/bin/systemctl","--user","kill","--kill-whom=main",
                "--signal="+("SIGUSR2" if wanted else "SIGUSR1"),"surface-osk.service"],
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=2).returncode
            if status==0:
                policy.visible=wanted
        time.sleep(.4)

if __name__=="__main__":
    main()
