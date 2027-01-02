import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "common/desktop" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

cfg = load("configure")
browser = load("browser")
watch = load("session-watch")

def base(home):
    unit = home / cfg.UNIT
    unit.parent.mkdir(parents=True)
    unit.write_text("WorkingDirectory=%h/.local/share/faceboard-app/app\n"
        "ExecStart=%h/.local/bin/mise exec node@24.24.0 -- "
        "%h/.local/share/faceboard-app/app/node_modules/.bin/faceboard serve --port 2525 "
        "--settings-command %h/.local/share/faceboard-app/app/node_modules/faceboard-setup/common/pending/settings/faceboard-settings --browser-profile-dir %h/snap/chromium/common/faceboard-kiosk --browser-profile-dir %h/snap/chromium/common/faceboard-manual\n")
    return unit

class DesktopInstall(unittest.TestCase):
    def test_configuration_and_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            unit = base(home)
            before = unit.read_bytes()
            files = cfg.preflight(home)
            self.assertFalse((home / ".config/labwc").exists())
            self.assertIn(cfg.MODE, files)
            cfg.apply(home)
            self.assertEqual(unit.read_bytes(), before)
            self.assertEqual(json.loads((home / cfg.MODE).read_text()), {"kiosk":True})
            menu = ET.parse(home / ".config/labwc/menu.xml").getroot()
            self.assertEqual([x.get("label") for x in menu.find("menu").findall("item")],
                             ["ホーム", "ブラウザ", "ターミナル", "ログアウト"])
            ET.parse(home / ".config/labwc/rc.xml")
            theme = home / ".config/labwc/themerc-override"
            self.assertEqual(theme.read_text(),
                             "window.button.width: 44\n"
                             "window.button.height: 44\n"
                             "window.button.spacing: 6\n"
                             "window.titlebar.padding.width: 4\n")
            self.assertEqual(theme.stat().st_mode & 0o777, 0o600)
            self.assertTrue((home / ".config/labwc/autostart").stat().st_mode & 0o100)
            for rel in files:
                self.assertTrue((home / rel).is_file())
            new_unit = (home / (cfg.PREFIX + "faceboard.service.d/40-desktop.conf")).read_text()
            self.assertIn("FACEBOARD_SETTINGS_KIOSK_READY=1", new_unit)
            self.assertIn("--display-mode-file", new_unit)
            self.assertNotIn("Requires=faceboard.service", (home / (cfg.PREFIX + "faceboard-kiosk.service")).read_text())
            ime = (home / (cfg.PREFIX + "faceboard-ime.service")).read_text()
            # No [Install]: starting from default.target races the
            # compositor and D-Bus activation without WAYLAND_DISPLAY.
            self.assertNotIn("[Install]", ime)
            self.assertIn("ExecStartPre=-/usr/bin/pkill -x fcitx5", ime)
            self.assertIn("ExecStart=/usr/bin/fcitx5", ime)
            self.assertIn("Restart=on-failure", ime)
            dbus = (home / ".local/share/dbus-1/services/org.fcitx.Fcitx5.service").read_text()
            self.assertIn("SystemdService=faceboard-ime.service", dbus)
            self.assertIn("faceboard-ime.service", (home / ".config/labwc/shutdown").read_text())
            templates = ROOT / "devices/surface-go2/pending/japanese-osk"
            self.assertEqual(ime, (templates / "faceboard-ime.service").read_text())
            self.assertEqual(dbus, (templates / "org.fcitx.Fcitx5.service").read_text())
            with self.assertRaises(ValueError):
                cfg.apply(home)
            self.assertEqual(cfg.rollback(home), [])
            for rel in files:
                self.assertFalse((home / rel).exists())
            self.assertEqual(unit.read_bytes(), before)
            cfg.apply(home)   # retry is safe

    def test_actual_configure_private_parent_under_umask_002(self):
        for existing in (False, True):
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                unit = base(home)
                config = home / ".config/faceboard"
                if existing:
                    config.mkdir(mode=0o700)
                    config.chmod(0o775)
                    (config / "operator-note").write_text("keep")
                env = {**os.environ, "HOME": str(home)}
                entry = [sys.executable, "-B", str(ROOT / "common/desktop/configure.py")]
                def run(action):
                    return subprocess.run(entry + [action], env=env, umask=0o002,
                                          capture_output=True, timeout=10)
                before = unit.read_bytes()
                self.assertEqual(run("check").returncode, 0)
                self.assertEqual(config.exists(), existing)
                result = run("apply")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(config.stat().st_mode & 0o777, 0o775 if existing else 0o700)
                self.assertEqual((config / "waybar").stat().st_mode & 0o777, 0o700)
                self.assertEqual((config / "waybar/config.json").stat().st_mode & 0o777, 0o600)
                self.assertEqual(unit.read_bytes(), before)
                if existing:
                    self.assertEqual((config / "operator-note").read_text(), "keep")
                self.assertEqual(run("rollback").returncode, 0)
                self.assertEqual(config.stat().st_mode & 0o777, 0o775 if existing else 0o700)

    def test_actual_configure_refuses_symlink_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            base(home)
            target = home / "other"
            target.mkdir()
            config = home / ".config/faceboard"
            config.symlink_to(target, target_is_directory=True)
            result = subprocess.run(
                [sys.executable, "-B", str(ROOT / "common/desktop/configure.py"), "apply"],
                env={**os.environ, "HOME": str(home)}, umask=0o002,
                capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertTrue(config.is_symlink())
            self.assertEqual(list(target.iterdir()), [])
            self.assertFalse((home / ".config/labwc").exists())

    def test_existing_file_and_mode_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            base(home)
            p = home / ".config/labwc/rc.xml"
            p.parent.mkdir()
            p.write_text("existing")
            with self.assertRaises(ValueError):
                cfg.apply(home)
            self.assertEqual(p.read_text(), "existing")
            p.unlink()
            mode = home / cfg.MODE
            mode.parent.mkdir()
            mode.write_text('{"kiosk":false}')
            cfg.apply(home)
            self.assertEqual(mode.read_text(), '{"kiosk":false}')
            self.assertEqual(cfg.rollback(home), [])
            self.assertEqual(mode.read_text(), '{"kiosk":false}')

    def test_existing_and_edited_theme_preserved(self):
        rel = ".config/labwc/themerc-override"
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            base(home)
            theme = home / rel
            theme.parent.mkdir()
            theme.write_text("window.button.width: 36\n")
            with self.assertRaises(ValueError):
                cfg.apply(home)
            self.assertEqual(theme.read_text(), "window.button.width: 36\n")
            theme.unlink()
            cfg.apply(home)
            theme.write_text("window.button.width: 48\n")
            self.assertEqual(cfg.rollback(home), [rel])
            self.assertEqual(theme.read_text(), "window.button.width: 48\n")

    def test_edited_files_not_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            base(home)
            cfg.apply(home)
            mode = home / cfg.MODE
            mode.write_text('{"kiosk":false}')
            self.assertEqual(cfg.rollback(home), [cfg.MODE])
            self.assertEqual(mode.read_text(), '{"kiosk":false}')

    def test_symlink_and_invalid_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            base(home)
            labwc = home / ".config/labwc"
            labwc.symlink_to(home / "elsewhere")
            with self.assertRaises(ValueError):
                cfg.preflight(home)
            labwc.unlink()
            cfg.apply(home)
            manifest = home / cfg.MANIFEST
            manifest.write_text('{"../../outside":"bad"}')
            with self.assertRaises(ValueError):
                cfg.rollback(home)
            self.assertTrue((home / cfg.MODE).is_file())

class BrowserMode(unittest.TestCase):
    def test_args_and_state(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            mode = home / "mode"
            self.assertTrue(browser.kiosk_mode(mode))
            mode.write_text('{"kiosk":false}')
            self.assertFalse(browser.kiosk_mode(mode))
            mode.write_text('invalid')
            self.assertTrue(browser.kiosk_mode(mode))
            for kiosk, expected in ((True,"faceboard-kiosk"),(False,"faceboard-normal")):
                args = browser.command(home,kiosk)
                self.assertEqual(args[:3], ["/usr/bin/snap","run","chromium"])
                self.assertIn("--user-data-dir="+str(home/"snap/chromium/common"/expected),args)
                self.assertEqual("--kiosk" in args,kiosk)
                self.assertEqual("--new-window" in args,not kiosk)
                self.assertIn("--remote-debugging-port=0",args)
                self.assertFalse(any("no-sandbox" in a or ("remote-debugging" in a and a!="--remote-debugging-port=0") for a in args))
                self.assertEqual(args[-1],"http://127.0.0.1:2525/")

    def test_modes_and_session_end(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(browser.Path,"home",return_value=Path(directory)):
            mode = Path(directory) / ".config/faceboard/kiosk-mode.json"
            mode.parent.mkdir(parents=True)
            mode.write_text('{"kiosk":false}')
            with patch.object(browser.sys,"argv",["browser.py","home"]), patch.object(browser.subprocess,"run") as run:
                browser.main()
                self.assertEqual(run.call_args.args[0][-1],"faceboard-normal-browser.service")
            with patch.object(browser.sys,"argv",["browser.py","mode"]), patch.dict(browser.os.environ,{"WAYLAND_DISPLAY":"wayland-0"}), patch.object(browser.subprocess,"run") as run, patch.object(browser.os,"execl"):
                browser.main()
                self.assertEqual(run.call_args.args[0][-1],"faceboard-normal-browser.service")
            with patch.dict(watch.os.environ,{"WAYLAND_DISPLAY":"wayland-0","XDG_RUNTIME_DIR":directory}), patch.object(watch,"socket_identity",side_effect=[(1,2),(1,2),None]),patch.object(watch,"current_labwc",return_value=None),patch.object(watch,"ime_available",return_value=True),patch.object(watch.time,"sleep"),patch.object(watch.subprocess,"run") as run:
                watch.main()
                self.assertEqual(run.call_args_list[0].args[0][-3:],["faceboard-kiosk.service","faceboard-desktop-taskbar.service","faceboard-ime.service"])
                self.assertEqual(run.call_args_list[-1].args[0][-4:],list(watch.UNITS))
            with patch.dict(watch.os.environ,{"WAYLAND_DISPLAY":"wayland-0","XDG_RUNTIME_DIR":directory}), patch.object(watch,"socket_identity",side_effect=[(1,2),None]),patch.object(watch,"current_labwc",return_value=None),patch.object(watch,"ime_available",return_value=False),patch.object(watch.time,"sleep"),patch.object(watch.subprocess,"run") as run:
                watch.main()
                self.assertNotIn("faceboard-ime.service", run.call_args_list[0].args[0])

if __name__ == "__main__":
    unittest.main()
