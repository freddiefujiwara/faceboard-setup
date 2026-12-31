#!/usr/bin/python3
"""Synthetic operator-installed executable; no shell or network."""
import json
import sys
from pathlib import Path

raw = sys.stdin.buffer.read(4097)
data = json.loads(raw)
if len(raw) > 4096 or data != {"version": 1, "task": "Append the approved fixture README line and verify it."}:
    sys.exit(1)
path = Path("README.md")
if path.read_bytes() != b"# Development fixture\n":
    sys.exit(1)
with path.open("ab") as f:
    f.write(b"Fixture verification passed.\n")
if path.read_bytes() != b"# Development fixture\nFixture verification passed.\n":
    sys.exit(1)
