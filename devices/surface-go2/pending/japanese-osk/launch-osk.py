#!/usr/bin/env python3
"""Touch-only keyboard launcher; settings mode is local and allowlisted."""
import json
import os
from pathlib import Path
import signal
import sys

MODES=("code","simple","none")
def mode(path):
    try:
        value=json.loads(path.read_text())["layout"]
        return value if value in MODES else "simple"
    except (OSError, ValueError, KeyError, TypeError):
        return "simple"
def args(binary,layout):
    if layout not in MODES: raise ValueError("unsupported keyboard")
    if layout=="none": return []
    sequence="code,special" if layout=="code" else "full,special"
    return [str(binary),"--hidden","-L","350","-H","450","-l",sequence,"--landscape-layers",sequence]
def main():
    layout=mode(Path(os.environ.get("XDG_CONFIG_HOME",Path.home()/".config"))/"faceboard/keyboard-mode.json")
    argv=args(Path.home()/".local/bin/wvkbd-programming-v0.20",layout)
    if len(sys.argv)==2 and sys.argv[1]=="--print":
        print(json.dumps(argv));return
    if len(sys.argv)!=1: raise SystemExit(2)
    if not argv:
        for sig in (signal.SIGUSR1,signal.SIGUSR2):
            signal.signal(sig,signal.SIG_IGN)
        while True: signal.pause()
    os.execv(str(argv[0]),argv)
if __name__=="__main__": main()
