#!/usr/bin/env python3
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
helper = HERE.parent / "common/pending/settings/faceboard-settings"
sys.path.insert(0, str(helper.parent))
spec = importlib.util.spec_from_loader("device_settings", importlib.machinery.SourceFileLoader("device_settings", str(helper)))
settings = importlib.util.module_from_spec(spec)
spec.loader.exec_module(settings)
CAPS = {"wifi": True, "kiosk": True, "restart": True}
NETWORK = {"ssid": "Phone: hotspot", "bssid": "aa:bb:cc:dd:ee:ff", "security": "psk", "signal": 87, "active": False}


class DeviceSettingsTests(unittest.TestCase):
    def test_typed_networks_parse_and_sort(self):
        self.assertEqual(settings.fields(r"a\:b:xy\\z"), ["a:b", "xy\\z"])
        output = ("*:AA\\:BB\\:CC\\:DD\\:EE\\:FF:Phone\\: hotspot:WPA2 WPA3:87\n"
                  ":00\\:11\\:22\\:33\\:44\\:55:Guest:--:40\n"
                  ":00\\:11\\:22\\:33\\:44\\:56:Enterprise:WPA2 802.1X:99\n"
                  ":bad:SSID:WPA2:100\n"
                  ":00\\:11\\:22\\:33\\:44\\:57:Bad:WPA2:no\n")
        with patch.object(settings, "run", return_value=subprocess.CompletedProcess([], 0, output)) as run:
            result = settings.networks(True)
            self.assertEqual([r["ssid"] for r in result], ["Phone: hotspot", "Enterprise", "Guest"])
            self.assertEqual([r["security"] for r in result], ["psk", "unsupported", "open"])
            self.assertEqual(result[0]["bssid"], "aa:bb:cc:dd:ee:ff")
            self.assertTrue(result[0]["active"])
            self.assertEqual(run.call_args.args[0][-2:], ["--rescan", "yes"])

    def test_available_and_restart_boundaries(self):
        with patch.object(settings.shutil, "which", return_value="/usr/bin/tool"), patch.object(settings, "run", return_value=subprocess.CompletedProcess([], 0, "wifi\nethernet\n")) as run:
            self.assertTrue(settings.wifi_available())
            self.assertTrue(settings.unit_active("faceboard.service"))
            self.assertTrue(settings.queue_restart("faceboard.service"))
            self.assertEqual(run.call_args.args[0][-4:], ["/usr/bin/systemctl", "--user", "restart", "faceboard.service"])
            with self.assertRaises(ValueError):
                settings.queue_restart("arbitrary.service")
        with patch.object(settings.shutil, "which", return_value=None):
            self.assertFalse(settings.wifi_available())
            self.assertFalse(settings.unit_active("faceboard.service"))

    def test_status_scan_connection_and_failure(self):
        with tempfile.TemporaryDirectory() as td, patch.object(settings, "CONFIG", Path(td) / "config.json"), patch.object(settings, "capabilities", return_value=CAPS), patch.object(settings, "networks", return_value=[NETWORK]):
            self.assertIsNone(settings.handle({"action": "status"})["network"])
            self.assertEqual(settings.handle({"action": "scan"})["networks"], [NETWORK])
            request = {"action": "connect", "ssid": NETWORK["ssid"], "bssid": NETWORK["bssid"], "password": "secret-test"}
            with patch.object(settings, "networks", side_effect=[[NETWORK], [{**NETWORK, "active": True}]]), patch.object(settings, "connect_wifi", return_value=True) as connect:
                result = settings.handle(request)
                self.assertEqual(result["network"], NETWORK["ssid"])
                self.assertNotIn("secret-test", json.dumps(result))
                connect.assert_called_once_with(NETWORK["bssid"], "secret-test")
            with patch.object(settings, "connect_wifi", return_value=False):
                with self.assertRaises(RuntimeError):
                    settings.handle(request)
            with patch.object(settings, "connect_wifi", return_value=True):
                with self.assertRaises(RuntimeError):
                    settings.handle(request)  # fail unless association is observed
            for bad in ({**request, "bssid": "fake"}, {**request, "ssid": "wrong"}, {**request, "password": "a\n"}, {"action": "shell"}):
                with self.assertRaises(ValueError):
                    settings.handle(bad)
            with patch.object(settings, "networks", return_value=[{**NETWORK, "security": "unsupported"}]):
                with self.assertRaises(ValueError):
                    settings.handle(request)

    def test_actual_pty_does_not_put_secret_in_argv(self):
        # Only this synthetic executable runs, never actual NetworkManager.
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / "nmcli"
            fake.write_text("#!/usr/bin/env python3\n"
                            "import sys\n"
                            "assert sys.argv[1:] == ['--wait','20','--ask','device','wifi','connect','aa:bb:cc:dd:ee:ff']\n"
                            "print('Password:',end='',flush=True)\n"
                            "assert sys.stdin.isatty()\n"
                            "sys.exit(0 if input()=='test-secret' else 1)\n")
            fake.chmod(0o700)
            with patch.dict(settings.ENV, {"PATH": td + os.pathsep + os.environ.get("PATH", "")}), patch.object(settings, "wifi_connect_allowed", return_value=True):
                self.assertTrue(settings.connect_wifi("aa:bb:cc:dd:ee:ff", "test-secret"))
                self.assertFalse(settings.connect_wifi("aa:bb:cc:dd:ee:ff", "wrong"))

    def test_connect_permission_gate(self):
        actions = ("network-control", "settings.modify.own", "settings.modify.system")
        text = "\n".join("org.freedesktop.NetworkManager." + a + ":yes" for a in actions)
        with patch.object(settings, "run", return_value=subprocess.CompletedProcess([], 0, text)):
            self.assertTrue(settings.wifi_connect_allowed())
        with patch.object(settings, "run", return_value=subprocess.CompletedProcess([], 0, text.replace(":yes", ":auth"))), patch.object(settings.pty, "fork") as fork:
            self.assertFalse(settings.connect_wifi(NETWORK["bssid"], "test-secret"))
            fork.assert_not_called()

    def test_mode_persistence_rollback_and_restart(self):
        with tempfile.TemporaryDirectory() as td, patch.object(settings, "CONFIG", Path(td) / "mode.json"), patch.object(settings, "capabilities", return_value=CAPS), patch.object(settings, "networks", return_value=[]):
            self.assertTrue(settings.read_mode())
            with patch.object(settings, "queue_restart", return_value=False):
                with self.assertRaises(RuntimeError):
                    settings.handle({"action": "kiosk", "enabled": False})
            self.assertFalse(settings.CONFIG.exists())
            with patch.object(settings, "queue_restart", return_value=True) as restart:
                self.assertFalse(settings.handle({"action": "kiosk", "enabled": False})["kiosk"])
                restart.assert_called_once_with("faceboard-kiosk.service")
            self.assertEqual(settings.CONFIG.stat().st_mode & 0o777, 0o600)
            with patch.object(settings, "queue_restart", return_value=False):
                with self.assertRaises(RuntimeError):
                    settings.handle({"action": "kiosk", "enabled": True})
            self.assertFalse(settings.read_mode())
            with patch.object(settings, "queue_restart", return_value=True) as restart:
                self.assertEqual(settings.handle({"action": "restart"}), {"ok": True})
                restart.assert_called_once_with("faceboard.service")
            with patch.object(settings, "queue_restart", return_value=False):
                with self.assertRaises(RuntimeError):
                    settings.handle({"action": "restart"})
            settings.CONFIG.write_text('{"kiosk":"false"}')
            with self.assertRaises(ValueError):
                settings.read_mode()

    def test_keyboard_layout_persistence_and_rollback(self):
        with tempfile.TemporaryDirectory() as td, patch.object(settings,"KEYBOARD_CONFIG",Path(td)/"keyboard.json"), patch.object(settings,"CONFIG",Path(td)/"mode.json"),patch.object(settings,"capabilities",return_value={**CAPS,"keyboard":True}),patch.object(settings,"networks",return_value=[]):
            self.assertEqual(settings.handle({"action":"status"})["keyboard"],"simple")
            with patch.object(settings,"restart_keyboard",return_value=True) as restart:
                self.assertEqual(settings.handle({"action":"keyboard","layout":"code"})["keyboard"],"code")
                restart.assert_called_once()
                self.assertEqual(settings.handle({"action":"keyboard","layout":"none"})["keyboard"],"none")
            with patch.object(settings,"restart_keyboard",side_effect=[False,True]):
                with self.assertRaises(RuntimeError):
                    settings.handle({"action":"keyboard","layout":"simple"})
            self.assertEqual(settings.read_keyboard(),"none")
            with self.assertRaises(ValueError):
                settings.handle({"action":"keyboard","layout":"bad"})
            with patch.object(settings,"capabilities",return_value=CAPS):
                with self.assertRaises(ValueError):
                    settings.handle({"action":"keyboard","layout":"code"})

    def test_fail_closed_without_capability(self):
        caps = {key: False for key in CAPS}
        with patch.object(settings, "capabilities", return_value=caps):
            self.assertEqual(settings.handle({"action": "status"})["capabilities"], caps)
            for action in ["scan", "connect", "kiosk", "restart"]:
                with self.assertRaises(ValueError):
                    settings.handle({"action": action})
        with patch.object(settings, "unit_active", return_value=True), patch.object(settings, "wifi_available", return_value=True), patch.object(settings.shutil, "which", return_value="/usr/bin/tool"), patch.dict(os.environ, {"FACEBOARD_SETTINGS_KIOSK_READY": "0"}):
            self.assertFalse(settings.capabilities()["kiosk"])


if __name__ == "__main__":
    unittest.main()
