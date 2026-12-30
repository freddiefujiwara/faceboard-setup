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

    def test_manual_socket_opens_tab_and_preferences_are_guaranteed(self):
        import json, os, socket, time
        fixture = FIXTURE.replace(
            "const spawn=(program,args)=>{console.log(JSON.stringify(args));if(!args.includes('--remote-debugging-pipe'))process.exit(0);};",
            "const spawn=(program,args)=>{writeFileSync(join(home,'spawns.jsonl'),JSON.stringify(args)+'\\n',{flag:'a'});return {once(){},on(){},kill(){}};};",
        )
        self.assertNotEqual(fixture, FIXTURE)
        patched = module.prepare(fixture)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            script = root / "controller.mjs"
            script.write_text(patched)
            mode = root / "faceboard/kiosk-mode.json"
            mode.parent.mkdir()
            mode.write_text(json.dumps({"kiosk": False}))
            prefs_path = root / "snap/chromium/common/faceboard-manual/Default/Preferences"
            prefs_path.parent.mkdir(parents=True)
            # custom_chrome_frame has disappeared; other keys must survive.
            prefs_path.write_text(json.dumps({"browser": {"other": 5}, "homepage": "https://example.invalid/", "other": "keep"}))
            env = {**os.environ, "HOME": td, "XDG_CONFIG_HOME": td}
            proc = subprocess.Popen(["node", str(script)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                sock_path = root / "test.sock"
                for _ in range(100):
                    if sock_path.exists():
                        break
                    if proc.poll() is not None:
                        raise AssertionError(proc.stdout.read())
                    time.sleep(0.05)
                self.assertTrue(sock_path.exists(), "manual mode socket was not created")
                def request(message):
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                        conn.settimeout(5)
                        conn.connect(str(sock_path))
                        conn.sendall(message.encode())
                        conn.shutdown(socket.SHUT_WR)
                        return conn.recv(64).decode()
                self.assertEqual(request("https://example.com/\n"), "OK\n")
                self.assertEqual(request("not a url\n"), "ERROR\n")
                spawns = [json.loads(line) for line in (root / "spawns.jsonl").read_text().splitlines()]
                self.assertTrue(any("https://example.com/" in args for args in spawns), spawns)
                prefs = json.loads(prefs_path.read_text())
                self.assertFalse(prefs["browser"]["custom_chrome_frame"])
                self.assertTrue(prefs["browser"]["show_home_button"])
                self.assertEqual(prefs["browser"]["other"], 5)
                self.assertEqual(prefs["homepage"], "https://example.invalid/")
                self.assertEqual(prefs["other"], "keep")
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)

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
