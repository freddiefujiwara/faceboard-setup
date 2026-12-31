import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("voice_provider", ROOT / "common/pending/settings/voice_provider.py")
voice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(voice)

class Voice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.key = Path(self.tmp.name) / "gemini-key.json"
        self.states = {"faceboard-muse.service": [True, True], "faceboard-gemini.service": [False, False]}
        self.commands = []
        self.fail = None

    def write(self, filename, data):
        filename.write_text(json.dumps(data))
        filename.chmod(0o600)

    def ctl(self, action, unit, *other):
        self.commands.append((action, unit, *other))
        if self.fail == (action, unit):
            self.fail = None
            return SimpleNamespace(returncode=1, stdout="")
        state = self.states[unit]
        if action == "show":
            return SimpleNamespace(returncode=0, stdout="loaded\n")
        if action == "is-enabled":
            return SimpleNamespace(returncode=0 if state[0] else 1, stdout="enabled" if state[0] else "disabled")
        if action == "is-active":
            return SimpleNamespace(returncode=0 if state[1] else 1, stdout="active" if state[1] else "inactive")
        if action in ("stop", "start", "restart"):
            state[1] = action != "stop"
        elif action in ("enable", "disable"):
            state[0] = action == "enable"
        return SimpleNamespace(returncode=0, stdout="")

    def test_switch_and_reuse_key(self):
        with patch.object(voice, "systemctl", self.ctl):
            self.assertTrue(voice.available())
            self.assertEqual(voice.state(self.key), {"provider": "muse", "keyConfigured": False})
            with self.assertRaises(ValueError):
                voice.switch({"provider": "gemini", "apiKey": ""}, self.key, self.write)
            result = voice.switch({"provider": "gemini", "apiKey": "sample_key"}, self.key, self.write)
            self.assertEqual(result, {"provider": "gemini", "keyConfigured": True})
            self.assertNotIn("sample_key", json.dumps(result))
            self.assertEqual(self.key.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.states, {"faceboard-muse.service": [False, False], "faceboard-gemini.service": [True, True]})
            self.assertLess(self.commands.index(("stop", "faceboard-muse.service")), self.commands.index(("start", "faceboard-gemini.service")))
            count = len([x for x in self.commands if x[0] in ("start", "restart", "stop", "enable", "disable")])
            voice.switch({"provider": "gemini", "apiKey": ""}, self.key, self.write)
            self.assertEqual(len([x for x in self.commands if x[0] in ("start", "restart", "stop", "enable", "disable")]), count)
            voice.switch({"provider": "gemini", "apiKey": "new_key"}, self.key, self.write)
            self.assertIn(("restart", "faceboard-gemini.service"), self.commands)
            voice.switch({"provider": "muse", "apiKey": ""}, self.key, self.write)
            self.assertEqual(voice.read_key(self.key), "new_key")
            self.assertEqual(self.states, {"faceboard-muse.service": [True, True], "faceboard-gemini.service": [False, False]})

    def test_failure_rolls_back_key_and_services(self):
        with patch.object(voice, "systemctl", self.ctl):
            self.fail = ("start", "faceboard-gemini.service")
            with self.assertRaises(RuntimeError):
                voice.switch({"provider":"gemini", "apiKey":"sample"}, self.key, self.write)
            self.assertFalse(self.key.exists())
            self.assertEqual(self.states, {"faceboard-muse.service": [True, True], "faceboard-gemini.service": [False, False]})
            self.write(self.key, {"apiKey": "old"})
            self.fail = ("enable", "faceboard-gemini.service")
            with self.assertRaises(RuntimeError):
                voice.switch({"provider":"gemini", "apiKey":"replacement"}, self.key, self.write)
            self.assertEqual(voice.read_key(self.key), "old")
            self.assertEqual(self.states, {"faceboard-muse.service": [True, True], "faceboard-gemini.service": [False, False]})

    def test_invalid_inputs_and_file_permissions(self):
        for provider,key in [("bad",""),("muse","abc"),("gemini"," "),("gemini",None)]:
            with self.assertRaises(ValueError):
                voice.switch({"provider":provider,"apiKey":key},self.key,self.write)
        self.write(self.key, {"apiKey":"test"})
        self.key.chmod(0o644)
        with self.assertRaises(ValueError): voice.read_key(self.key)
        self.key.unlink()
        target=self.key.with_name("target");self.write(target, {"apiKey":"test"})
        self.key.symlink_to(target)
        with self.assertRaises(ValueError): voice.read_key(self.key)
        self.key.unlink();self.write(self.key, {"apiKey":""})
        with self.assertRaises(ValueError): voice.read_key(self.key)
        with patch.object(voice,"systemctl",side_effect=OSError):
            self.assertFalse(voice.available())

    def test_voice_update_lock_blocks_concurrent_settings_switch(self):
        with patch.object(voice, 'systemctl', self.ctl):
            with voice.provider_lock(self.key):
                with self.assertRaises(RuntimeError):
                    voice.switch({'provider':'gemini','apiKey':'fixture'},self.key,self.write)
            self.assertEqual(self.commands,[])
            self.assertFalse(self.key.exists())

if __name__ == "__main__":
    unittest.main()
