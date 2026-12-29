import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "common/pending/faceboard_volume_wake.py"
spec = importlib.util.spec_from_file_location("faceboard_volume_wake", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
wakeable = module.wakeable


class WakeGuard(unittest.TestCase):
    def test_idle(self):
        self.assertTrue(wakeable({"buttons": [
            {"id": "microphone", "icon": "microphone", "enabled": True}
        ]}))

    def test_active_call_is_not_wakeable(self):
        self.assertFalse(wakeable({"buttons": [
            {"id": "microphone", "label": "×", "enabled": True}
        ]}))

    def test_disabled(self):
        self.assertFalse(wakeable({"buttons": [
            {"id": "microphone", "icon": "microphone", "enabled": False}
        ]}))

    def test_other_id(self):
        self.assertFalse(wakeable({"buttons": [
            {"id": "answer", "icon": "microphone", "enabled": True}
        ]}))

    def test_missing_wrong_type_or_ambiguous(self):
        idle = {"id": "microphone", "icon": "microphone", "enabled": True}
        for overlay in (None, [], {}, {"buttons": None}, {"buttons": []},
                        {"buttons": [None]}, {"buttons": [idle, idle]},
                        {"buttons": [{**idle, "enabled": 1}]}):
            with self.subTest(overlay=overlay):
                self.assertFalse(wakeable(overlay))


if __name__ == "__main__":
    unittest.main()
