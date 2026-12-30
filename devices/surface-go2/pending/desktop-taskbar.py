#!/usr/bin/env python3
"""Show a Waybar task list only in explicitly selected normal mode."""
import json
import os
from pathlib import Path
import signal
import subprocess
import time


def normal_mode(path):
    try:
        value = json.loads(path.read_text())
        return isinstance(value, dict) and value.get("kiosk") is False
    except (OSError, ValueError):
        return False


class Taskbar:
    def __init__(self, launch):
        self.launch = launch
        self.process = None
        self.retry_at = 0

    def stop(self):
        process, self.process = self.process, None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def tick(self, normal, now):
        if not normal:
            self.stop()
            self.retry_at = 0
            return
        if self.process is not None:
            if self.process.poll() is None:
                return
            self.process = None
            self.retry_at = now + 3
        if now >= self.retry_at:
            try:
                self.process = self.launch()
            except OSError:
                self.retry_at = now + 3


def main():
    config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "faceboard"
    command = ["/usr/bin/waybar", "-c", str(config / "waybar/config.json"),
               "-s", str(config / "waybar/style.css")]
    bar = Taskbar(lambda: subprocess.Popen(command))
    stopping = False

    def stop_signal(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop_signal)
    signal.signal(signal.SIGINT, stop_signal)
    try:
        while not stopping:
            bar.tick(normal_mode(config / "kiosk-mode.json"), time.monotonic())
            time.sleep(0.5)
    finally:
        bar.stop()


if __name__ == "__main__":
    main()
