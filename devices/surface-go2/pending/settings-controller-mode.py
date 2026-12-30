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
            "import { chmodSync, mkdirSync, rmSync, readFileSync, existsSync, writeFileSync } from 'node:fs';",
        " const launchT=Date.now();const child=spawn('/snap/bin/chromium',":
            " " + marker + "\n"
            " const modePath=join(process.env.XDG_CONFIG_HOME||join(home,'.config'),'faceboard','kiosk-mode.json');\n"
            " let kiosk=true;try{const mode=JSON.parse(readFileSync(modePath,'utf8'));if(typeof mode?.kiosk==='boolean')kiosk=mode.kiosk;}catch{}\n"
            " if(!test&&!kiosk){\n"
            " const manualProfile=join(home,'snap/chromium/common','faceboard-manual');\n"
            " const defaultProfile=join(manualProfile,'Default');mkdirSync(defaultProfile,{recursive:true,mode:0o700});\n"
            " const preferences=join(defaultProfile,'Preferences');if(!existsSync(preferences))writeFileSync(preferences,JSON.stringify({browser:{custom_chrome_frame:false,show_home_button:true},homepage:start,homepage_is_newtabpage:false}),{flag:'wx',mode:0o600});\n"
            " rmSync(sock,{force:true});\n"
            " const idle=setInterval(()=>{},60000);let shuttingDown=false,manual=null;\n"
            " const args=['--user-data-dir='+manualProfile,'--ozone-platform=wayland','--no-first-run','--no-default-browser-check'];\n"
            " function launchManual(url){const child=spawn('/snap/bin/chromium',[...args,url],{stdio:'inherit'});manual=child;console.log('MANUAL_BROWSER_LAUNCHED');\n"
            " child.once('error',()=>{if(manual===child)manual=null;clearInterval(idle);process.exit(1);});\n"
            " child.once('exit',()=>{if(manual===child)manual=null;if(shuttingDown)process.exit(0);console.log('MANUAL_BROWSER_CLOSED');});}\n"
            " launchManual(start);\n"
            " const stop=()=>{if(shuttingDown)return;shuttingDown=true;clearInterval(idle);if(manual)manual.kill('SIGTERM');else process.exit(0);};\n"
            " process.once('SIGTERM',stop);process.once('SIGINT',stop);\n"
            " process.on('SIGUSR2',()=>{if(shuttingDown)return;if(!manual){launchManual('about:blank');return;}const child=spawn('/snap/bin/chromium',[...args,'--new-window','about:blank'],{stdio:'ignore'});child.on('error',()=>{});});\n"
            " await new Promise(()=>{});\n"
            " }\n"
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
