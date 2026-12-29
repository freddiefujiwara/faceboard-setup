import importlib.util
from pathlib import Path
import tempfile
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


if __name__ == "__main__":
    unittest.main()
