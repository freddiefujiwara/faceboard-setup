import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
helper=Path(__file__).resolve().parent.parent/"devices/surface-go2/pending/chromium-system-frame.py"
spec=importlib.util.spec_from_file_location("system_frame",helper)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class SystemFrame(unittest.TestCase):
    def test_preserve_preferences_and_disable_custom_frame(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            path=root/"Default"/"Preferences"
            path.parent.mkdir()
            path.write_text('{"browser":{"other":5,"custom_chrome_frame":true},"other":"日本"}')
            path.chmod(0o600)
            module.apply(path)
            self.assertEqual(json.loads(path.read_text()),{"browser":{"other":5,"custom_chrome_frame":False},"other":"日本"})
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            module.apply(path)
            self.assertFalse(json.loads(path.read_text())["browser"]["custom_chrome_frame"])
            (root/"SingletonLock").symlink_to("host-42")
            before=path.read_bytes()
            with self.assertRaises(ValueError):
                module.apply(path)
            self.assertEqual(path.read_bytes(),before)
    def test_home_only_preserves_frame_and_other_settings(self):
        data=module.manual_home({"browser":{"custom_chrome_frame":True},"other":"untouched"})
        self.assertEqual(data["homepage"],"http://127.0.0.1:2525/")
        self.assertTrue(data["browser"]["show_home_button"])
        self.assertTrue(data["browser"]["custom_chrome_frame"])
        self.assertEqual(data["other"],"untouched")
    def test_missing_browser_and_invalid(self):
        self.assertEqual(module.system_frame({"other":1}),{"other":1,"browser":{"custom_chrome_frame":False}})
        for value in ([],{"browser":None}):
            with self.assertRaises(ValueError):
                module.system_frame(value)
if __name__=="__main__":
    unittest.main()
