import importlib.util
from pathlib import Path
import unittest
spec=importlib.util.spec_from_file_location("auto",Path(__file__).resolve().parent.parent/"devices/surface-go2/pending/desktop-osk-auto.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Tests(unittest.TestCase):
    def test_focus_only(self):
        self.assertTrue(m.focused(" IC [example] program:foot frontend:wayland focus:1"))
        self.assertFalse(m.focused("focus:0"))
    def test_manual_hide_then_next_focus(self):
        p=m.Policy()
        self.assertEqual(p.decide(True,"",0),(True,False))
        self.assertEqual(p.decide(True,"hide",.2),(False,False))
        self.assertEqual(p.decide(True,"hide",2),(False,False))
        self.assertEqual(p.decide(False,"hide",3),(False,False))
        self.assertEqual(p.decide(False,"hide",4),(False,True))
        self.assertEqual(p.decide(True,"",5),(True,False))
    def test_blur_debounce_and_manual_show(self):
        p=m.Policy()
        self.assertEqual(p.decide(False,"show",0),(True,False))
        self.assertEqual(p.decide(True,"",1),(True,False))
        self.assertEqual(p.decide(False,"",2),(None,False))
        self.assertEqual(p.decide(False,"",3),(False,False))
        self.assertEqual(p.decide(None,"",4),(None,False))
if __name__=="__main__": unittest.main()
