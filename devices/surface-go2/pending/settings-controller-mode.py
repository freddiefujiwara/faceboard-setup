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
            "import { chmodSync, mkdirSync, rmSync, readFileSync } from 'node:fs';",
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
