#!/usr/bin/env python3
"""Stage Labwc touch-friendly desktop controls without replacing user config."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET

def child(parent, name):
    node = parent.find(name)
    return node if node is not None else ET.SubElement(parent, name)

def configure(rc, menu, helper, taskbar=False):
    root = ET.fromstring(rc)
    if root.tag != "labwc_config":
        raise ValueError("unexpected Labwc config")
    theme = child(root, "theme")
    child(child(theme, "titlebar"), "layout").text = "menu:iconify,max,close"
    child(theme, "maximizedDecoration").text = "titlebar"
    for place in ("MenuItem", "MenuHeader"):
        font=next((n for n in theme.findall("font") if n.get("place")==place),None)
        if font is None:
            font=ET.SubElement(theme,"font",{"place":place})
        child(font,"name").text="sans"
        child(font,"size").text="18"
    child(child(root, "core"), "decoration").text = "server"
    # Follow the client decoration request. Forcing SSD on Chromium
    # causes duplicate buttons if the client draws its own frame.
    rules = root.find("windowRules")
    if rules is not None:
        for rule in list(rules.findall("windowRule")):
            if rule.attrib == {"identifier":"chromium*","serverDecoration":"yes"} and len(rule)==0:
                rules.remove(rule)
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

        for item in target.findall("item"):
            action=item.find("action")
            if item.get("label") in ("Windows","ウィンドウ一覧") and action is not None and action.get("menu")=="client-list-combined-menu":
                target.remove(item)
        if taskbar:
            for entry in list(target.findall("menu")):
                if entry.attrib == {"id": "client-list-combined-menu", "label": "ウィンドウ一覧"} and len(entry) == 0:
                    target.remove(entry)
        if not taskbar and name=="root-menu" and not any(n.get("id")=="client-list-combined-menu" for n in target.findall("menu")):
            ET.SubElement(target,"menu",{"id":"client-list-combined-menu","label":"ウィンドウ一覧"})
        for item in list(target.findall("item")):
            action=item.find("action")
            if item.get("label")=="Faceboard" and action is not None and action.get("command")=="systemctl --user restart faceboard-kiosk.service":
                target.remove(item)
        if name=="root-menu" and not any(i.get("label")=="ブラウザ" for i in target.findall("item")):
            ET.SubElement(ET.SubElement(target,"item",{"label":"ブラウザ"}),"action",{"name":"Execute","command":f"{helper} browser"})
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
    parser.add_argument("--taskbar",action="store_true",help="remove the old generated window-list entry after Waybar verification")
    args=parser.parse_args()
    if not args.helper.is_absolute() or any(c.isspace() for c in str(args.helper)):
        parser.error("helper must be an absolute path without whitespace")
    rc,menu=configure(args.rc.read_text(),args.menu.read_text() if args.menu.exists() else None,args.helper,args.taskbar)
    args.output.mkdir(mode=0o700)
    (args.output/"rc.xml").write_text(rc)
    (args.output/"menu.xml").write_text(menu)
