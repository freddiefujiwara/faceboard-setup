"""Opt-in regression test of an already running Surface kiosk controller.

This replaces an existing external tab with a local synthetic page and
returns home at the end. It does not interact with Muse, accounts or OSK.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import threading
import time

HOME = "http://127.0.0.1:2525/"
HTML = b"""<!doctype html><title>Local keyboard fixture</title>
<input type=text aria-label="Test input"><button>Blur</button>
<script>
const report=()=>fetch('/visibility',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({visible:document.visibilityState==='visible'})}).catch(()=>{});
document.addEventListener('visibilitychange',report); window.addEventListener('focus',report);
window.addEventListener('blur',report); setInterval(report,500); report();
</script>
"""
state = {"visible": None}
lock = threading.Lock()
slow_started = threading.Event()


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path not in ("/", "/slow"):
            self.send_error(404)
            return
        if self.path == "/slow":
            slow_started.set()
            time.sleep(2)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(HTML)))
        self.end_headers()
        self.wfile.write(HTML)

    def do_POST(self):
        if self.path != "/visibility" or self.headers.get("Content-Length", "") not in ("16", "17", "18", "19"):
            # Only fixed, tiny boolean messages are accepted.
            self.send_error(400)
            return
        try:
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if set(data) != {"visible"} or type(data["visible"]) is not bool:
                raise ValueError()
            with lock:
                state["visible"] = data["visible"]
        except (ValueError, TypeError):
            self.send_error(400)
            return
        self.send_response(204)
        self.end_headers()


def request(command, timeout=15):
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    sock = Path(runtime) / "faceboard-chromium.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(timeout)
        conn.connect(str(sock))
        conn.sendall((command + "\n").encode())
        conn.shutdown(socket.SHUT_WR)
        response = b""
        while not response.endswith(b"\n") and len(response) < 32:
            chunk = conn.recv(32 - len(response))
            if not chunk:
                break
            response += chunk
        return response


def wait_visible(expected):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        with lock:
            if state["visible"] is expected:
                return
        time.sleep(0.1)
    raise AssertionError(f"Expected fixture visibility {expected}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replace-external", action="store_true", required=True,
                        help="Confirm replacing the current external tab for the local test.")
    parser.add_argument("--keyboard-hold", type=int, choices=range(0,121), default=0, metavar="SECONDS",
                        help="Keep the fixture visible for a manual keyboard check (max 120s).")
    args=parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/"
    try:
        assert request(url) == b"OK\n"
        wait_visible(True)
        print("EXTERNAL_OPEN_OK")
        assert request("FOCUS_HOME", 3) == b"OK\n"
        wait_visible(False)
        print("FOCUS_HOME_OK")
        assert request("FOCUS_EXTERNAL", 3) == b"OK\n"
        wait_visible(True)
        print("FOCUS_EXTERNAL_OK")
        assert request("FOCUS_HOME", 3) == b"OK\n"
        wait_visible(False)
        print("HOME_REFOCUS_OK")
        assert request(HOME) == b"OK\n"
        assert request("FOCUS_EXTERNAL", 3) == b"ERROR\n"
        print("HOME_CLOSE_EXTERNAL_OK")
        with lock:
            state["visible"] = None
        result = []
        opening = threading.Thread(target=lambda: result.append(request(url + "slow")), daemon=True)
        opening.start()
        assert slow_started.wait(10), "Slow local page was not requested"
        assert request("FOCUS_HOME", 3) == b"OK\n"
        opening.join(20)
        assert result == [b"OK\n"], "Slow URL command did not complete"
        wait_visible(False)
        print("SLOW_EXTERNAL_HOME_PRIORITY_OK")
        if args.keyboard_hold:
            assert request("FOCUS_EXTERNAL", 3) == b"OK\n"
            wait_visible(True)
            print("Tap the local test input and check keyboard blur/refocus now.", flush=True)
            time.sleep(args.keyboard_hold)
    finally:
        try:
            request(HOME)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
