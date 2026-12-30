#!/usr/bin/env python3
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

pending = Path(__file__).resolve().parent.parent / "devices/surface-go2/pending"
spec = importlib.util.spec_from_file_location("desktop_taskbar", pending / "desktop-taskbar.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class DesktopTaskbar(unittest.TestCase):
    def test_missing_malformed_and_explicit_normal(self):
        with tempfile.TemporaryDirectory() as tmp:
            mode = Path(tmp) / "mode.json"
            self.assertFalse(module.normal_mode(mode))
            for content in ("{", "null", "[]", "{}", '{"kiosk":true}', '{"kiosk":0}'):
                mode.write_text(content)
                self.assertFalse(module.normal_mode(mode))
            mode.write_text('{"kiosk":false}')
            self.assertTrue(module.normal_mode(mode))

    def test_launch_once_and_stop_in_kiosk(self):
        proc = Mock()
        proc.poll.return_value = None
        launch = Mock(return_value=proc)
        bar = module.Taskbar(launch)
        bar.tick(False, 0)
        launch.assert_not_called()
        bar.tick(True, 1)
        bar.tick(True, 2)
        launch.assert_called_once()
        bar.tick(False, 3)
        proc.terminate.assert_called_once()
        proc.wait.assert_called_once_with(timeout=2)
        bar.tick(False, 4)
        self.assertIsNone(bar.process)
        bar.tick(True, 5)
        self.assertEqual(launch.call_count, 2)

    def test_crash_and_failed_launch_backoff(self):
        gone = Mock()
        gone.poll.return_value = 1
        next_proc = Mock()
        launch = Mock(side_effect=[gone, OSError(), next_proc])
        bar = module.Taskbar(launch)
        for now in (0, 1, 2, 3, 4, 5, 6, 7):
            bar.tick(True, now)
        self.assertEqual(launch.call_count, 3)
        self.assertIs(bar.process, next_proc)

    def test_terminate_timeout(self):
        proc = Mock()
        proc.poll.return_value = None
        proc.wait.side_effect = [subprocess.TimeoutExpired("waybar", 2), 0]
        bar = module.Taskbar(lambda: proc)
        bar.tick(True, 1)
        bar.stop()
        proc.kill.assert_called_once()
        self.assertIsNone(bar.process)

    def test_shipped_taskbar_is_touchable_and_activates_windows(self):
        config = json.loads((pending / "waybar/config.json").read_text())
        self.assertGreaterEqual(config["height"], 44)
        self.assertTrue(config["exclusive"])
        self.assertEqual(config["modules-left"], ["wlr/taskbar"])
        self.assertEqual(config["wlr/taskbar"]["on-click"], "activate")
        self.assertFalse(config["wlr/taskbar"]["tooltip"])
        self.assertIn("desktop-taskbar.py", (pending / "desktop-taskbar.service").read_text())


if __name__ == "__main__":
    unittest.main()
