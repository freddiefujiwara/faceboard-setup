import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
spec=importlib.util.spec_from_file_location("launch",Path(__file__).resolve().parent.parent/"devices/surface-go2/pending/japanese-osk/launch-osk.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class KeyboardLaunch(unittest.TestCase):
    def test_mode_and_args(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"keyboard-mode.json"
            self.assertEqual(m.mode(p),"simple")
            for mode,sequence in (("code","code,special"),("simple","full,special"),("none",None)):
                p.write_text(json.dumps({"layout":mode}))
                self.assertEqual(m.mode(p),mode)
                args=m.args(Path("/tmp/keyboard"),mode)
                if sequence:
                    self.assertIn(sequence,args)
                    self.assertNotIn("--no-feedback",args)
                else:
                    self.assertEqual(args,[])
            p.write_text('{"layout":"invalid"}')
            self.assertEqual(m.mode(p),"simple")
if __name__=="__main__": unittest.main()
