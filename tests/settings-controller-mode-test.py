#!/usr/bin/env python3
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

helper = Path(__file__).resolve().parent.parent / "devices/surface-go2/pending/settings-controller-mode.py"
spec = importlib.util.spec_from_file_location("controller_mode", helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

# The actual launch flags and style marker, surrounded by a local stub.
FIXTURE = """import { chmodSync, mkdirSync, rmSync } from 'node:fs';
import { join } from 'node:path';
const home=process.env.HOME,test=false,profile='fake',start='http://127.0.0.1:2525/',sock=join(home,'test.sock');
const spawn=(program,args)=>{console.log(JSON.stringify(args));if(!args.includes('--remote-debugging-pipe'))process.exit(0);};
 const launchT=Date.now();const child=spawn('/snap/bin/chromium',['--remote-debugging-pipe','--user-data-dir='+profile,'--no-first-run','--no-default-browser-check','--disable-session-crashed-bubble','--overscroll-history-navigation=0','--disable-features=OverscrollHistoryNavigation,TouchpadOverscrollHistoryNavigation',...(test?['--headless']:['--kiosk','--ozone-platform=wayland']),'http://127.0.0.1:2525/'],{});
const kioskStyle='html,body{overscroll-behavior-x:none!important}html,body,*{cursor:none!important}';
"""


class ControllerModeTests(unittest.TestCase):
    def test_synthetic_controller_uses_the_same_mode_file(self):
        import json, os
        patched = module.prepare(FIXTURE)
        self.assertNotIn("cursor:none", patched)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            script = root / "controller.mjs"
            script.write_text(patched)
            env = {**os.environ, "HOME": td, "XDG_CONFIG_HOME": td}
            mode = root / "faceboard/kiosk-mode.json"
            mode.parent.mkdir()
            for data, expected in [(None, True), ({"kiosk": False}, False), ({"kiosk": True}, True), ({"kiosk": "false"}, True)]:
                if data is None:
                    mode.unlink(missing_ok=True)
                else:
                    mode.write_text(json.dumps(data))
                args = json.loads(subprocess.check_output(["node", str(script)], env=env))
                self.assertEqual("--kiosk" in args, expected)
                self.assertEqual("--remote-debugging-pipe" in args, expected)
                if expected:
                    self.assertIn("--user-data-dir=fake", args)
                else:
                    self.assertIn("--user-data-dir="+td+"/snap/chromium/common/faceboard-manual", args)
                    prefs=json.loads((root/"snap/chromium/common/faceboard-manual/Default/Preferences").read_text())
                    self.assertFalse(prefs["browser"]["custom_chrome_frame"])
                    self.assertTrue(prefs["browser"]["show_home_button"])
                    self.assertEqual(prefs["homepage"],"http://127.0.0.1:2525/")
                    self.assertNotIn("--remote-debugging-port", " ".join(args))
                self.assertIn("--ozone-platform=wayland", args)

    def test_exact_source_guard_and_output_only(self):
        with self.assertRaises(ValueError):
            module.prepare("other source")
        with self.assertRaises(ValueError):
            module.prepare(module.prepare(FIXTURE))
        with tempfile.TemporaryDirectory() as td:
            source, output = (Path(td) / name for name in ("controller.mjs", "staged.mjs"))
            source.write_text(FIXTURE)
            completed = subprocess.run(["python3", str(helper), str(source), str(output)], capture_output=True)
            self.assertEqual(completed.returncode, 0)
            self.assertEqual(source.read_text(), FIXTURE)
            self.assertEqual(output.stat().st_mode & 0o777, 0o700)
            self.assertNotEqual(subprocess.run(["python3", str(helper), str(source), str(output)], capture_output=True).returncode, 0)
            self.assertNotEqual(subprocess.run(["python3", str(helper), str(source), str(source)], capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
