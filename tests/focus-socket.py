import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import unittest

CLI = Path(__file__).resolve().parents[1] / "devices/surface-go2/pending/tab-focus/surface-web-focus"


class FocusSocket(unittest.TestCase):
    def test_literal_commands_and_fragmented_reply(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "XDG_RUNTIME_DIR": tmp}
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
                server.bind(str(Path(tmp) / "faceboard-chromium.sock"))
                server.listen()
                seen = []

                def serve():
                    for response in ((b"O", b"K\n"), (b"ERROR\n",)):
                        conn, _ = server.accept()
                        with conn:
                            data = b""
                            while (chunk := conn.recv(256)):
                                data += chunk
                            seen.append(data)
                            for chunk in response:
                                conn.sendall(chunk)
                thread = threading.Thread(target=serve, daemon=True)
                thread.start()
                self.assertEqual(subprocess.run([str(CLI), "home"], env=env).returncode, 0)
                self.assertEqual(subprocess.run([str(CLI), "external"], env=env).returncode, 1)
                thread.join(5)
                self.assertEqual(seen, [b"FOCUS_HOME\n", b"FOCUS_EXTERNAL\n"])
                self.assertEqual(subprocess.run([str(CLI), "https://example.com"], env=env).returncode, 2)

    def test_missing_socket(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(subprocess.run([str(CLI), "home"], env={
                **os.environ, "XDG_RUNTIME_DIR": tmp
            }).returncode, 1)


if __name__ == "__main__":
    unittest.main()
