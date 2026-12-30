#!/usr/bin/env python3
import importlib.util
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET
helper=Path(__file__).resolve().parent.parent/"devices/surface-go2/pending/desktop-controls.py"
spec=importlib.util.spec_from_file_location("desktop_controls",helper)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class DesktopControls(unittest.TestCase):
    def test_preserve_rc_and_menu_and_idempotence(self):
        rc='<labwc_config><keyboard><default/><keybind key="XF86AudioRaiseVolume"><action name="Execute" command="volume up"/></keybind></keyboard></labwc_config>'
        existing='<openbox_menu><menu id="root-menu"><item label="Existing"><action name="Execute" command="other"/></item></menu></openbox_menu>'
        output, menu=module.configure(rc,existing,Path("/tmp/desktop-osk"))
        config=ET.fromstring(output)
        self.assertEqual(config.find("keyboard/keybind/action").get("command"),"volume up")
        self.assertEqual(config.find("theme/titlebar/layout").text,"menu:iconify,max,close")
        self.assertEqual(config.find("theme/maximizedDecoration").text,"titlebar")
        self.assertEqual(config.find("theme/font[@place='MenuItem']/size").text,"18")
        self.assertIsNone(config.find("windowRules/windowRule"))
        parsed=ET.fromstring(menu)
        self.assertEqual(len(parsed.findall(".//item[@label='Show keyboard']")),2)
        self.assertEqual(len(parsed.findall(".//item[@label='Hide keyboard']")),2)
        self.assertEqual(parsed.find(".//item[@label='Existing']/action").get("command"),"other")
        self.assertEqual(parsed.find(".//menu[@id='client-list-combined-menu']").get("label"),"ウィンドウ一覧")
        self.assertEqual(module.configure(output,menu,Path("/tmp/desktop-osk")),(output,menu))
    def test_taskbar_removes_only_generated_window_list(self):
        rc,menu=module.configure("<labwc_config/>",None,Path("/tmp/desktop-osk"))
        rc,menu=module.configure(rc,menu,Path("/tmp/desktop-osk"),taskbar=True)
        self.assertIsNone(ET.fromstring(menu).find(".//menu[@id='client-list-combined-menu']"))
        self.assertEqual(module.configure(rc,menu,Path("/tmp/desktop-osk"),taskbar=True),(rc,menu))
        self.assertIsNotNone(ET.fromstring(menu).find(".//item[@label='ブラウザ']"))
        self.assertIsNotNone(ET.fromstring(menu).find(".//item[@label='Terminal']"))
    def test_default_menu_and_reject_invalid(self):
        _,menu=module.configure("<labwc_config/>",None,Path("/tmp/desktop-osk"))
        parsed=ET.fromstring(menu)
        self.assertEqual(parsed.find(".//item[@label='Maximize / Restore']/action").get("name"),"ToggleMaximize")
        self.assertEqual(parsed.find(".//item[@label='Show keyboard']/action").get("command"),"/tmp/desktop-osk show")
        with self.assertRaises(ValueError):
            module.configure("<bad/>",None,Path("/tmp/desktop-osk"))
if __name__=="__main__":
    unittest.main()
