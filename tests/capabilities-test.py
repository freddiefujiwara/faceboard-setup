import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import unittest

HELPER = Path(__file__).resolve().parents[1] / "common/capabilities/faceboard-capability"
loader = importlib.machinery.SourceFileLoader("capability", str(HELPER))
spec = importlib.util.spec_from_loader(loader.name, loader)
cap = importlib.util.module_from_spec(spec)
loader.exec_module(cap)

class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.conf = self.root / "faceboard"
        self.conf.mkdir(mode=0o700)
        self.path = self.conf / "capabilities.json"
        self.sock = self.root / "faceboard-capabilities.sock"
        self.env = dict(os.environ, XDG_CONFIG_HOME=str(self.root), XDG_RUNTIME_DIR=str(self.root))
    def tearDown(self):
        self.temp.cleanup()
    def config(self, data):
        self.path.write_text(json.dumps({"version": 1, **data}))
        self.path.chmod(0o600)
    def run_helper(self, *args):
        return subprocess.run([str(HELPER), *args], env=self.env, text=True, capture_output=True, timeout=10)
    def run_server(self, result, *args, mode=0o600):
        received = []
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(self.sock)); self.sock.chmod(mode); server.listen()
            server.settimeout(2)
            def handle():
                try:
                    with server.accept()[0] as conn:
                        data = b""
                        while (part := conn.recv(4096)):
                            data += part
                        received.append(json.loads(data))
                        conn.sendall((json.dumps(result) + "\n").encode())
                except TimeoutError:
                    pass
            thread = threading.Thread(target=handle)
            thread.start()
            result = self.run_helper(*args)
            thread.join(3)
        self.sock.unlink()
        return result, received
    def test_missing_socket_and_unsafe_config_fail_closed(self):
        result = self.run_helper("discover")
        self.assertEqual(json.loads(result.stdout), {"ok": True, "readPublic": False, "openRegistered": False, "readDrive": False})
        self.assertEqual(self.run_helper("read-public").returncode, 1)
        self.config({"tools": {"Calendar": {"url": "https://example.invalid/secret"}}})
        self.path.chmod(0o644)
        result = self.run_helper("open-registered", "Calendar")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", ""))
    def test_actual_socket_read_only_anon(self):
        result, requests = self.run_server({"version": 1, "ok": True, "public": True, "source": "anonymous", "text": "Public fixture"}, "read-public")
        self.assertEqual(json.loads(result.stdout), {"ok": True, "text": "Public fixture"})
        self.assertEqual(requests, [{"version": 1, "operation": "read_public"}])
        for wrong in [{"source": "authenticated"}, {"public": False}, {"text": "x" * 8001}, {"cookie": "bad"}]:
            response = {"version": 1, "ok": True, "public": True, "source": "anonymous", "text": "Private fixture", **wrong}
            result, _ = self.run_server(response, "read-public")
            self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", ""))
    def test_magic_link_is_only_local_socket_not_stdout(self):
        link = "https://example.invalid/tool?key=FIXTURE_SECRET"
        self.config({"tools": {"Calendar": {"url": link}}})
        result, requests = self.run_server({"version": 1, "ok": True, "opened": True}, "open-registered", "Calendar")
        self.assertEqual(requests, [{"version": 1, "operation": "open_registered", "url": link}])
        self.assertEqual(json.loads(result.stdout), {"ok": True, "opened": True})
        self.assertNotIn("FIXTURE_SECRET", result.stdout + result.stderr)
        for args in [("open-registered", "Other"), ("open-registered", "https://example.invalid/"), ("open-registered", "Calendar", "extra")]:
            self.assertNotEqual(self.run_helper(*args).returncode, 0)
        self.config({"tools": {"Calendar": {"url": "http://example.invalid/?token=bad"}}})
        self.assertEqual(self.run_helper("open-registered", "Calendar").returncode, 1)
    def test_discover_requires_capability_handshake(self):
        self.config({"tools": {"Calendar": {"url": "https://example.invalid"}}})
        response = {"version": 1, "ok": True, "capabilities": ["read_public", "open_registered"]}
        result, requests = self.run_server(response, "discover")
        self.assertEqual(requests, [{"version": 1, "operation": "discover"}])
        self.assertEqual(json.loads(result.stdout), {"ok": True, "readPublic": True, "openRegistered": True, "readDrive": False})
        result, requests = self.run_server(response, "discover", mode=0o666)
        self.assertEqual(requests, [])
        self.assertFalse(json.loads(result.stdout)["readPublic"])
    def test_drive_exact_alias_and_read_only_fixture(self):
        config = {"drive": {"enabled": True, "accessToken": "FIXTURE_TOKEN", "files": {"Report": {"id": "fixture_id", "allowModelRead": True}}}}
        calls = []
        def fixture(url, token):
            calls.append((url, token))
            if "fields=" in url:
                return "application/json", b'{"mimeType":"application/vnd.google-apps.document","trashed":false}'
            return "text/plain", b"Test data"
        self.assertEqual(cap.drive_read(config, "Report", get=fixture), {"ok": True, "text": "Test data"})
        self.assertEqual(calls, [("https://www.googleapis.com/drive/v3/files/fixture_id?fields=mimeType%2Ctrashed", "FIXTURE_TOKEN"), ("https://www.googleapis.com/drive/v3/files/fixture_id/export?mimeType=text%2Fplain", "FIXTURE_TOKEN")])
        with self.assertRaises(ValueError):
            cap.drive_read(config, "Other", get=fixture)
        config["drive"]["files"]["Report"]["allowModelRead"] = False
        with self.assertRaises(ValueError):
            cap.drive_read(config, "Report", get=fixture)
        self.assertEqual(len(calls), 2)
        self.assertIsNone(cap.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.invalid"))
    def test_drive_plain_text_and_mime_gate(self):
        config = {"drive": {"enabled": True, "accessToken": "fixture", "files": {"Report": {"id": "fixture", "allowModelRead": True}}}}
        calls = []
        def fixture(url, token):
            calls.append(url)
            return ("application/json", b'{"mimeType":"text/plain","trashed":false}') if "fields=" in url else ("text/plain", b"plain text")
        self.assertEqual(cap.drive_read(config, "Report", get=fixture)["text"], "plain text")
        self.assertTrue(calls[-1].endswith("?alt=media"))
        with self.assertRaises(ValueError):
            cap.drive_read(config, "Report", get=lambda *_: ("application/json", b'{"mimeType":"application/pdf","trashed":false}'))
        with self.assertRaises(ValueError):
            cap.drive_read(config, "Report", get=lambda *_: ("application/json", b'{"mimeType":"text/plain","trashed":true}'))
        with self.assertRaises(ValueError):
            cap.drive_read(config, "Report", get=lambda *_: ("text/html", b"<html>"))
        with self.assertRaises(ValueError):
            cap.clean_text("x" * 8001)

if __name__ == "__main__":
    unittest.main()
