#!/usr/bin/env python3
"""Prepare a separate, reviewed Surface controller with local mode support."""
import argparse
import os
from pathlib import Path


def prepare(source):
    # Match the tested live layout, not an arbitrary JavaScript file.
    marker = "// faceboard-settings-mode-v1"
    if marker in source:
        raise ValueError("controller already has mode support")
    replacements = {
        "import { chmodSync, mkdirSync, rmSync } from 'node:fs';":
            "import { chmodSync, mkdirSync, rmSync, readFileSync, existsSync } from 'node:fs';",
        " const launchT=Date.now();const child=spawn('/snap/bin/chromium',":
            " " + marker + "\n"
            " const modePath=join(process.env.XDG_CONFIG_HOME||join(home,'.config'),'faceboard','kiosk-mode.json');\n"
            " let kiosk=true;try{const mode=JSON.parse(readFileSync(modePath,'utf8'));if(typeof mode?.kiosk==='boolean')kiosk=mode.kiosk;}catch{}\n"
            " const launchT=Date.now();const child=spawn('/snap/bin/chromium',",
        "...(test?['--headless']:['--kiosk','--ozone-platform=wayland'])":
            "...(test?['--headless']:[...(kiosk?['--kiosk']:[]),'--ozone-platform=wayland'])",
        # The server now sends a self-hosted stylesheet. Inline style
        # injection is blocked by Faceboard's CSP in ordinary Chromium.
        "html,body,*{cursor:none!important}": "",
    }
    for old, new in replacements.items():
        if source.count(old) != 1:
            raise ValueError("controller layout differs; manual review needed")
        source = source.replace(old, new, 1)
    # Older kiosk controllers only poll the two managed pages. Normal
    # Chromium has arbitrary tabs and native controls. Give native controls
    # a manual OSK override while retaining page focus management.
    if "async function pollOsk()" in source:
        old = "async function pollOsk(){if(oskBusy)return;oskBusy=true;try{let visible=false;for(const id of [homeId,externalId].filter(Boolean)){"
        new = """const manualOskPath=join(process.env.XDG_RUNTIME_DIR||'/run/user/'+process.getuid(),'faceboard-osk-manual');
 const extraOskSessions=new Map();let manualOsk=false;
 async function pollOsk(){if(oskBusy)return;oskBusy=true;try{
 if(!kiosk&&existsSync(manualOskPath)){if(!manualOsk){manualOsk=true;oskVisible=null;}updateOsk(true);return;}
 if(manualOsk){manualOsk=false;oskVisible=null;oskNoFocusSince=Date.now()-1000;}
 let visible=false;let ids=[homeId,externalId].filter(Boolean);
 if(!kiosk){const result=await call('Target.getTargets',{});ids=(result.targetInfos||[]).filter(t=>t.type==='page').map(t=>t.targetId);
 for(const [id,sid] of extraOskSessions){if(!ids.includes(id)){extraOskSessions.delete(id);try{await call('Target.detachFromTarget',{sessionId:sid});}catch{}}}}
 for(const id of ids){try{"""
        if source.count(old) != 1:
            raise ValueError("unexpected OSK controller layout")
        source = source.replace(old, new, 1)
        old = "if(id!==homeId){if(oskTarget!==id){"
        new = "if(id!==homeId&&!kiosk){if(!extraOskSessions.has(id)){const s=await call('Target.attachToTarget',{targetId:id,flatten:true});extraOskSessions.set(id,s.sessionId);}sid=extraOskSessions.get(id);}else if(id!==homeId){if(oskTarget!==id){"
        if source.count(old) != 1:
            raise ValueError("unexpected OSK session layout")
        source = source.replace(old, new, 1)
        old = "if(res.result?.value===true){visible=true;break;}}updateOsk(visible);"
        new = "if(res.result?.value===true){visible=true;break;}}catch{extraOskSessions.delete(id);}}updateOsk(visible);"
        if source.count(old) != 1:
            raise ValueError("unexpected OSK evaluation layout")
        source = source.replace(old, new, 1)
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("the original controller must stay unchanged")
    try:
        updated = prepare(args.source.read_text())
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700)
        with os.fdopen(fd, "w") as handle:
            handle.write(updated)
    except (OSError, ValueError) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
