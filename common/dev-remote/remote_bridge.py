#!/usr/bin/python3 -I
"""Dedicated SSH forced-command entrypoint. Never evaluates SSH_ORIGINAL_COMMAND."""
import os
import sys
from pathlib import Path
_source = Path(__file__).resolve().parent
_protocol = _source / "protocol.py"
if not _protocol.is_file() or _protocol.is_symlink():
    raise RuntimeError("Adjacent protocol unavailable")
sys.dont_write_bytecode = True
sys.path.insert(0, str(_source))
from protocol import MARKER, MAX, encode, parse, validate_request, worker_request, unavailable


def bridge(raw, original_command, socket_path, worker=worker_request):
    if original_command != MARKER:
        return unavailable()
    try:
        value = validate_request(parse(raw))
        return worker(value, socket_path)
    except Exception:
        return unavailable()


def main():
    # Fixed service-user runtime path; never accept a remote environment path.
    if len(sys.argv) != 1 or os.getuid() == 0:
        sys.stdout.buffer.write(encode(unavailable()))
        return 1
    try:
        # SSH transport client closes stdin after one bounded request.
        # Alarm also bounds direct/hostile clients that hold stdin open.
        import signal
        def timeout(*_):
            raise TimeoutError
        signal.signal(signal.SIGALRM, timeout)
        signal.alarm(6)
        raw = sys.stdin.buffer.read(MAX+1)
        path = Path("/run/user") / str(os.getuid()) / "faceboard-dev-jobs.sock"
        result = bridge(raw, os.environ.get("SSH_ORIGINAL_COMMAND"), path)
    except Exception:
        result = unavailable()
    finally:
        signal.alarm(0)
    sys.stdout.buffer.write(encode(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
