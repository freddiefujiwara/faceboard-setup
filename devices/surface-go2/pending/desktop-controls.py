#!/usr/bin/env python3
"""Stage Labwc touch-friendly desktop controls without replacing user config."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET

def child(parent, name):
    node = parent.find(name)
    return node if node is not None else ET.SubElement(parent, name)

def configure(rc, menu, helper):
    root = ET.fromstring(rc)
    if root.tag != "labwc_config":
        raise ValueError("unexpected Labwc config")
    theme = child(root, "theme")
    child(child(theme, "titlebar"), "layout").text = "menu:iconify,max,close"
    child(theme, "maximizedDecoration").text = "titlebar"
    child(child(root, "core"), "decoration").text = "server"
    rules = child(root, "windowRules")
    # Do not let Chromium's client decorations omit the window buttons.
    if not any(r.get("identifier") == "chromium*" for r in rules.findall("windowRule")):
        ET.SubElement(rules, "windowRule", {"identifier": "chromium*", "serverDecoration": "yes"})
    menus = ET.fromstring(menu) if menu else ET.Element("openbox_menu")
    if menus.tag != "openbox_menu":
        raise ValueError("unexpected Labwc menu")
    for name in ("root-menu", "client-menu"):
        target = next((n for n in menus.findall("menu") if n.get("id") == name), None)
        if target is None:
            target = ET.SubElement(menus, "menu", {"id": name, "label": "Faceboard"})
            if name == "client-menu":
                for label, action in (("Maximize / Restore", "ToggleMaximize"), ("Minimize", "Iconify"), ("Close", "Close")):
                    ET.SubElement(ET.SubElement(target,"item",{"label":label}),"action",{"name":action})
            else:
                ET.SubElement(ET.SubElement(target,"item",{"label":"Terminal"}),"action",{"name":"Execute","command":"foot"})
                ET.SubElement(ET.SubElement(target,"item",{"label":"Windows"}),"action",{"name":"ShowMenu","menu":"client-list-combined-menu"})
        for label, command in (("Show keyboard", "show"), ("Hide keyboard", "hide")):
            if not any(i.get("label") == label for i in target.findall("item")):
                ET.SubElement(ET.SubElement(target,"item",{"label":label}),"action",{"name":"Execute","command":f"{helper} {command}"})
    for doc in (root, menus):
        ET.indent(doc, space="  ")
    return ET.tostring(root,encoding="unicode")+"\n", ET.tostring(menus,encoding="unicode")+"\n"

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rc",type=Path)
    parser.add_argument("menu",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("helper",type=Path)
    args=parser.parse_args()
    if not args.helper.is_absolute() or any(c.isspace() for c in str(args.helper)):
        parser.error("helper must be an absolute path without whitespace")
    rc,menu=configure(args.rc.read_text(),args.menu.read_text() if args.menu.exists() else None,args.helper)
    args.output.mkdir(mode=0o700)
    (args.output/"rc.xml").write_text(rc)
    (args.output/"menu.xml").write_text(menu)
