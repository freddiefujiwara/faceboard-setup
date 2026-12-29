import importlib.util
from pathlib import Path
import tempfile
import os
import unittest

path = Path(__file__).with_name("device-audit.py")
spec = importlib.util.spec_from_file_location("device_audit", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class AuditTests(unittest.TestCase):
    def test_volume(self):
        self.assertEqual(module.volume_level("Volume: 0.85"), (85, False))
        self.assertEqual(module.volume_level("Volume: 2.00 [MUTED]"), (200, True))
        self.assertIsNone(module.volume_level("error"))

    def test_logs_only_strict_timing(self):
        self.assertEqual(module.ready_times("BROWSER_READY_MS=938\nsecret\nHOME_READY_MS=1485\nBROWSER_READY_MS=bad"),
                         {"BROWSER_READY_MS": 938, "HOME_READY_MS": 1485})

    def test_cap_hint(self):
        self.assertEqual(module.cap_status("['-l', '2.0']"), "200%")
        self.assertEqual(module.cap_status("wpctl set-volume -l 1.0"), "100%")
        self.assertIsNone(module.cap_status("-l 1.0 -l 2.0"))

    def test_audit_classification_and_no_raw_content(self):
        def probe(*args):
            if args[0] == "systemctl":
                return "active"
            if args[0] == "mise":
                return "private wrong output"
            if args[0] == "journalctl":
                return "HOME_READY_MS=1485\nprivate output"
            if args[0] == "wpctl":
                return "Volume: 1.50"
            if args[0] == "fcitx5-remote":
                return "2"
            return None
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / "gdm"
            config.write_text("AutomaticLoginEnable=true\nAutomaticLogin=private username\n")
            marker = home / "marker"
            marker.mkdir()
            rows = module.audit(probe, lambda: True, home, gdm_config=config, boot_marker=marker)
            self.assertEqual(module.exit_code(rows), 0)
            self.assertNotIn("private", repr(rows))
            self.assertIn(("Current volume", "PASS", "150%"), rows)
            failed = module.audit(probe, lambda: False, home, gdm_config=config, boot_marker=marker)
            self.assertEqual(module.exit_code(failed), 1)

    def test_surface_log_space_and_current_boot_filter(self):
        self.assertEqual(module.ready_times("BROWSER_READY_MS 3374\nHOME_READY_MS 4162\n"
                         "BROWSER_READY_MS 1045\nHOME_READY_MS 1696\nTWO_TAB_READY"),
                         {"BROWSER_READY_MS":1045,"HOME_READY_MS":1696})

    def test_surface_absolute_wpctl_and_default_path(self):
        source = 'result = subprocess.run(["/usr/bin/wpctl", "set-volume", "-l", "2.0", "@DEFAULT_AUDIO_SINK@", delta], check=False)'
        self.assertEqual(module.cap_status(source), "200%")
        self.assertIsNone(module.cap_status('if (level >= 2) print 200;'))
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            hook = home / ".local/bin/faceboard-volume-wake.py"
            hook.parent.mkdir(parents=True)
            hook.write_text(source)
            rows = module.audit(lambda *args: None, lambda: True, home, gdm_config=home/"gdm", boot_marker=home/"marker")
            self.assertIn(("Volume cap static hint","PASS","200%"), rows)

    def test_ssh_graphical_session_and_fcitx_registered(self):
        uid = os.getuid()
        def probe(*args):
            if args[0] == "loginctl":
                if args[1] == "list-sessions":
                    return f"2 {uid} private-name seat0\n3 {uid} private-name"
                if args[2] == "2":
                    return {"User":str(uid),"Seat":"seat0","Remote":"no","Active":"yes","Type":"wayland",
                            "LockedHint":"no","Service":"gdm-autologin","Class":"user","State":"active"}.get(args[3].split("=")[1])
            if args[0] == "systemctl" and args[-1] == "faceboard-ime.service":
                return "active"
            if args[0] == "busctl":
                self.assertEqual(args[-1], "org.fcitx.Fcitx5")
                return "b true"
            if args[0] == "journalctl":
                self.assertIn("-b", args)
                self.assertTrue(any("=|[[:space:]]+" in arg for arg in args))
                return "BROWSER_READY_MS 1045\nHOME_READY_MS 1696"
            return None
        with tempfile.TemporaryDirectory() as directory:
            home=Path(directory)
            rows=module.audit(probe,lambda:True,home,gdm_config=home/"gdm",boot_marker=home/"marker")
            self.assertIn(("Own graphical session","PASS","active unlocked autologin session"),rows)
            self.assertIn(("Fcitx5 service","PASS","active"),rows)
            self.assertIn(("Fcitx5 D-Bus name","PASS","registered"),rows)
            self.assertIn(("Fcitx5 input method","WARN","service registered; input state unavailable in this session"),rows)
            self.assertIn(("BROWSER_READY_MS","PASS","1045"),rows)
            self.assertIn(("HOME_READY_MS","PASS","1696"),rows)
            self.assertNotIn("private-name",repr(rows))
            def focused_probe(*args):
                if args[0]=="fcitx5-remote": return "0"
                return probe(*args)
            rows=module.audit(focused_probe,lambda:True,home,gdm_config=home/"gdm",boot_marker=home/"marker")
            self.assertIn(("Fcitx5 input method","PASS","no active input context; Japanese conversion not checked"),rows)


if __name__ == "__main__":
    unittest.main()
