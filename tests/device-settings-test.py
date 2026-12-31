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
    def setUp(self):
        # No read of host devices in these tests unless explicitly supplied fixtures.
        if self._testMethodName not in ("test_volume_read_set_and_bounds", "test_backlight_files_and_readback", "test_logind_fallback_targets_active_local_session_only"):
            guard = patch.object(settings, "read_levels", return_value={})
            guard.start()
            self.addCleanup(guard.stop)
        if not self._testMethodName.startswith("test_os_theme"):
            guard = patch.object(settings, "read_os_theme", return_value=None)
            guard.start()
            self.addCleanup(guard.stop)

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

    def test_volume_read_set_and_bounds(self):
        ok = lambda output="": subprocess.CompletedProcess([], 0, output)
        with patch.object(settings, "run", side_effect=[ok("Volume: 0.70 [MUTED]"), ok(), ok(), ok("Volume: 0.85")]) as run:
            self.assertEqual(settings.handle({"action": "volume", "percent": 85}), {"ok": True, "volume": 85})
            self.assertEqual(run.call_args_list[1].args[0], ["wpctl", "set-volume", "--limit", "2.0", "@DEFAULT_AUDIO_SINK@", "85%"])
            self.assertEqual(run.call_args_list[2].args[0], ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"])
        with patch.object(settings, "run", side_effect=[ok("Volume: 0.7"), ok(), ok("Volume: 0.00")]):
            self.assertEqual(settings.set_volume(0), 0)
        with patch.object(settings, "run", return_value=ok("unexpected")):
            with self.assertRaises(RuntimeError):
                settings.volume_state()
        with patch.object(settings, "run", side_effect=[ok("Volume: 1.00"), subprocess.CompletedProcess([], 1, "")]):
            with self.assertRaises(RuntimeError):
                settings.set_volume(200)
        with patch.object(settings, "set_volume") as set_volume, patch.object(settings, "set_brightness") as set_brightness:
            for action, minimum, maximum in [("volume", 0, 200), ("brightness", 5, 100)]:
                for value in [None, True, "50", 5.5, minimum-1, maximum+1]:
                    with self.assertRaises(ValueError):
                        settings.handle({"action": action, "percent": value})
            set_volume.assert_not_called()
            set_brightness.assert_not_called()

    def test_real_helper_entrypoint_with_fake_pipewire(self):
        # Exercise stdin, the real script and subprocess invocation; only the audio device is simulated.
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "volume"
            state.write_text("0.70")
            wpctl = Path(td) / "wpctl"
            wpctl.write_text("#!/usr/bin/env python3\n"
                             "import sys,pathlib\n"
                             f"state=pathlib.Path({str(state)!r})\n"
                             "args=sys.argv[1:]\n"
                             "if args==['get-volume','@DEFAULT_AUDIO_SINK@']: print('Volume: '+state.read_text())\n"
                             "elif args[:4]==['set-volume','--limit','2.0','@DEFAULT_AUDIO_SINK@']: state.write_text(str(int(args[4][:-1])/100))\n"
                             "else: sys.exit(7)\n")
            wpctl.chmod(0o700)
            env = {**os.environ, "PATH": td + os.pathsep + os.environ.get("PATH", "")}
            def request(data):
                result = subprocess.run([sys.executable, "-B", str(helper)], input=json.dumps(data),
                                        capture_output=True, text=True, env=env, check=True)
                return json.loads(result.stdout)
            self.assertEqual(request({"action":"volume","percent":88}), {"ok":True,"volume":88})
            self.assertEqual(state.read_text(), "0.88")
            self.assertEqual(request({"action":"volume","percent":"88; command"}), {"ok":False})
            self.assertEqual(state.read_text(), "0.88")

    def test_backlight_files_and_readback(self):
        with tempfile.TemporaryDirectory() as td, patch.object(settings, "BACKLIGHT", Path(td)):
            with self.assertRaises(RuntimeError):
                settings.backlight_device()
            backlight = Path(td) / "panel"
            backlight.mkdir()
            (backlight / "type").write_text("raw")
            (backlight / "max_brightness").write_text("937")
            (backlight / "brightness").write_text("468")
            self.assertEqual(settings.brightness_state(), (backlight, 937, 468, None))
            self.assertEqual(settings.handle({"action": "brightness", "percent": 5}), {"ok": True, "brightness": 5})
            self.assertEqual((backlight / "brightness").read_text(), "47\n")
            self.assertEqual(settings.set_brightness(100), 100)
            self.assertEqual((backlight / "brightness").read_text(), "937\n")
            with patch.object(settings, "volume_state", side_effect=FileNotFoundError):
                self.assertEqual(settings.read_levels(), {"brightness": 100})
            (backlight / "max_brightness").write_text("0")
            with self.assertRaises(ValueError):
                settings.backlight_device()

    def test_logind_fallback_targets_active_local_session_only(self):
        def done(output=""):
            return subprocess.CompletedProcess([], 0, output)
        props = f"Active=yes\nRemote=no\nType=wayland\nSeat=seat0\nUser={os.getuid()}\n"
        with patch.object(settings, "run", side_effect=[done("2\n"), done(props), done('o "/org/freedesktop/login1/session/_32"\n')]) as run:
            path = settings.local_display_session()
            self.assertEqual(path, "/org/freedesktop/login1/session/_32")
            self.assertEqual(run.call_args.args[0][-3:], ["GetSession", "s", "2"])
        for invalid in [props.replace("Remote=no", "Remote=yes"),props.replace("Active=yes","Active=no"),props.replace("Type=wayland","Type=tty")]:
            with patch.object(settings, "run", side_effect=[done("2"), done(invalid)]):
                with self.assertRaises(RuntimeError):
                    settings.local_display_session()
        with tempfile.TemporaryDirectory() as td:
            panel = Path(td) / "intel_backlight"
            with patch.object(settings, "brightness_state", return_value=(panel, 100, 50, path)), patch.object(settings, "backlight_device", return_value=(panel, 100, 65)), patch.object(settings, "run", return_value=done()) as run:
                self.assertEqual(settings.set_brightness(65),65)
                self.assertEqual(run.call_args.args[0][-5:], ["SetBrightness", "ssu", "backlight", "intel_backlight", "65"])
                self.assertIn("--allow-interactive-authorization=no", run.call_args.args[0])
            with patch.object(settings, "brightness_state", return_value=(panel, 100, 50, path)), patch.object(settings, "run", return_value=subprocess.CompletedProcess([],1,"")):
                with self.assertRaises(RuntimeError):
                    settings.set_brightness(65)

    def test_fail_closed_without_capability(self):
        caps = {key: False for key in CAPS}
        with patch.object(settings, "capabilities", return_value=caps):
            self.assertEqual(settings.handle({"action": "status"})["capabilities"], caps)
            for action in ["scan", "connect", "kiosk", "restart"]:
                with self.assertRaises(ValueError):
                    settings.handle({"action": action})
        with patch.object(settings, "unit_active", return_value=True), patch.object(settings, "wifi_available", return_value=True), patch.object(settings.shutil, "which", return_value="/usr/bin/tool"), patch.dict(os.environ, {"FACEBOARD_SETTINGS_KIOSK_READY": "0"}):
            self.assertFalse(settings.capabilities()["kiosk"])


    def test_os_theme_read_set_rollback_and_status(self):
        store = {"color-scheme": "default", "gtk-theme": "Yaru-dark"}
        fail_gtk = []
        def fake_run(args, timeout=6):
            self.assertEqual(args[:2], ["gsettings", args[1]])
            self.assertEqual(args[2], "org.gnome.desktop.interface")
            if args[1] == "get":
                return subprocess.CompletedProcess([], 0, f"'{store[args[3]]}'\n")
            if args[3] == "gtk-theme" and fail_gtk:
                return subprocess.CompletedProcess([], 1, "")
            store[args[3]] = args[4]
            return subprocess.CompletedProcess([], 0, "")
        with tempfile.TemporaryDirectory() as td:
            themes = Path(td)
            (themes / "Yaru-dark").mkdir()
            with patch.object(settings, "run", side_effect=fake_run), patch.object(settings, "THEME_DIRS", (themes,)):
                self.assertEqual(settings.os_theme_state(), "dark")  # default + -dark GTK theme
                store["gtk-theme"] = "Yaru"
                self.assertEqual(settings.os_theme_state(), "light")
                store["color-scheme"] = "prefer-dark"
                self.assertEqual(settings.os_theme_state(), "dark")
                store["color-scheme"] = "prefer-light"
                self.assertEqual(settings.os_theme_state(), "light")
                self.assertEqual(settings.handle({"action": "osTheme", "theme": "dark"}), {"ok": True, "osTheme": "dark"})
                self.assertEqual(store, {"color-scheme": "prefer-dark", "gtk-theme": "Yaru-dark"})
                self.assertEqual(settings.set_os_theme("dark"), "dark")  # already -dark, kept
                self.assertEqual(settings.handle({"action": "osTheme", "theme": "light"}), {"ok": True, "osTheme": "light"})
                self.assertEqual(store, {"color-scheme": "prefer-light", "gtk-theme": "Yaru"})
                store["gtk-theme"] = "Adwaita"  # no Adwaita-dark installed here
                self.assertEqual(settings.set_os_theme("dark"), "dark")
                self.assertEqual(store["gtk-theme"], "Yaru-dark")
                self.assertEqual(settings.gtk_theme_for("light", "Yaru"), "Yaru")
                with self.assertRaises(ValueError):
                    settings.handle({"action": "osTheme", "theme": "sepia"})
                # A failed GTK write restores the previous color scheme.
                store.update({"color-scheme": "prefer-light", "gtk-theme": "Yaru"})
                fail_gtk.append(True)
                with self.assertRaises(RuntimeError):
                    settings.set_os_theme("dark")
                self.assertEqual(store["color-scheme"], "prefer-light")
                fail_gtk.clear()
                store["color-scheme"] = "bogus"
                with self.assertRaises(RuntimeError):
                    settings.os_theme_state()
            with patch.object(settings, "run", return_value=subprocess.CompletedProcess([], 1, "")):
                with self.assertRaises(RuntimeError):
                    settings.gsettings_get("color-scheme")
                self.assertIsNone(settings.read_os_theme())
            with patch.object(settings, "read_os_theme", return_value="dark"), patch.object(settings, "capabilities", return_value=dict(CAPS)), patch.object(settings, "networks", return_value=[]), patch.object(settings, "CONFIG", Path(td) / "mode.json"):
                result = settings.handle({"action": "status"})
                self.assertEqual(result["osTheme"], "dark")
                self.assertTrue(result["capabilities"]["osTheme"])


if __name__ == "__main__":
    unittest.main()
