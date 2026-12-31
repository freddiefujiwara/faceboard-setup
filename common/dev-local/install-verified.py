#!/usr/bin/python3 -I
"""Operator-only, exact-integrity npm tarball staging for the immutable installer."""
import argparse
import base64
import gzip
import hashlib
import hmac
import io
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

# The launcher must be independently trusted before execution. These checks
# are defense in depth, not self-attestation by possibly compromised code.
FILES = (
    "common/dev-local/install.sh",
    "common/dev-local/local_worker.py",
    "common/dev-local/faceboard-dev-local-job",
    "common/dev-jobs/worker.py",
    "common/dev-trial/trial.py",
    "common/dev-trial/run_trial.py",
    "common/dev-trial/publish_trial.py",
    "common/dev-model/model_loop.py",
    "common/dev-model/pr_contract.py",
    "common/dev-github/broker.py",
)
ARCHIVE_MAX = 8 * 1024 * 1024
TAR_MAX = 16 * 1024 * 1024
MEMBER_MAX = 2 * 1024 * 1024
MEMBER_COUNT = 2048


def trusted_path(path, *, directory=False):
    """No links or writable ancestors, except root-owned sticky containers."""
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("unsafe path")
    for ancestor in reversed(path.parents):
        info = ancestor.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.getuid()):
            raise ValueError("unsafe ancestor")
        if info.st_mode & 0o022 and not (info.st_uid == 0 and info.st_mode & stat.S_ISVTX):
            raise ValueError("unsafe ancestor")
    info = path.lstat()
    expected = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not expected or info.st_uid not in (0, os.getuid()) or info.st_mode & 0o022:
        raise ValueError("unsafe path")
    if directory and info.st_uid != os.getuid():
        raise ValueError("unsafe home")
    if not directory and info.st_nlink != 1:
        raise ValueError("unsafe launcher")


def decode_integrity(value):
    if not re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", value, flags=re.ASCII):
        raise ValueError("invalid integrity")
    result = base64.b64decode(value[7:], validate=True)
    if len(result) != 64 or base64.b64encode(result).decode("ascii") != value[7:]:
        raise ValueError("invalid integrity")
    return result


def verified_archive(path, expected):
    # A downloaded archive may be group writable. Only a private in-memory
    # snapshot is used, and its independently supplied full digest must match.
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("unsafe archive path")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if (not stat.S_ISREG(before.st_mode) or before.st_uid not in (0, os.getuid())
                or before.st_nlink != 1 or not 0 < before.st_size <= ARCHIVE_MAX):
            raise ValueError("unsafe archive")
        compressed = stream.read(ARCHIVE_MAX + 1)
        after = os.fstat(stream.fileno())
        if (len(compressed) != before.st_size or before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns or before.st_ctime_ns != after.st_ctime_ns
                or after.st_nlink != 1):
            raise ValueError("archive changed")
    if not hmac.compare_digest(hashlib.sha512(compressed).digest(), expected):
        raise ValueError("integrity mismatch")
    # Bound decompression before parsing headers, including extended metadata.
    with gzip.GzipFile(fileobj=io.BytesIO(compressed), mode="rb") as stream:
        data = stream.read(TAR_MAX + 1)
    if len(data) > TAR_MAX:
        raise ValueError("archive too large")
    return data


def stage_files(data, root, files=FILES):
    selected = {"package/" + f: f for f in files}
    seen = set()
    staged = set()
    manifest = None
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        for member in archive:
            name = member.name
            parts = name.split("/")
            if (len(seen) >= MEMBER_COUNT or name in seen or parts[0] != "package"
                    or len(parts) < 2 or any(p in ("", ".", "..") for p in parts)
                    or any(ord(c) < 32 or ord(c) == 127 or c == "\\" for c in name)
                    or len(name) > 1024):
                raise ValueError("unsafe archive entry")
            seen.add(name)
            if member.type == tarfile.DIRTYPE and name not in selected and name != "package/package.json":
                if member.size != 0:
                    raise ValueError("unsafe directory")
                continue
            if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or member.sparse is not None:
                raise ValueError("nonregular archive entry")
            if not 0 <= member.size <= MEMBER_MAX:
                raise ValueError("entry too large")
            if name not in selected and name != "package/package.json":
                continue
            with archive.extractfile(member) as stream:
                content = stream.read(MEMBER_MAX + 1)
            if len(content) != member.size:
                raise ValueError("entry size mismatch")
            if name == "package/package.json":
                manifest = json.loads(content)
                continue
            if not content:
                raise ValueError("empty installer entry")
            path = root / selected[name]
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
            staged.add(name)
    if (staged != set(selected) or type(manifest) is not dict or manifest.get("name") != "faceboard-setup"
            or not isinstance(manifest.get("version"), str)
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", manifest["version"])):
        raise ValueError("wrong package or incomplete archive")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Verify exact npm tarball; no installation unless --apply is supplied.")
    parser.add_argument("--tarball", required=True, type=Path)
    parser.add_argument("--integrity", required=True)
    parser.add_argument("--variant", choices=("v1","v2","v3"),default="v1")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    old_umask = os.umask(0o077)
    try:
        if os.getuid() == 0:
            raise ValueError("unprivileged required")
        launcher = Path(__file__).absolute()
        trusted_path(launcher)
        home = Path(os.environ["HOME"])
        trusted_path(home, directory=True)
        data = verified_archive(args.tarball, decode_integrity(args.integrity))
        with tempfile.TemporaryDirectory(prefix=".faceboard-verified-", dir=home) as directory:
            stage = Path(directory)
            files=FILES if args.variant=="v1" else tuple(f.replace("common/dev-local/","common/dev-local-v2/",1) if f.startswith("common/dev-local/") else f for f in FILES)
            if args.variant=="v3":
                files=("common/dev-local-v3/install.sh",)+tuple(f for f in files[1:] if f!="common/dev-local-v2/faceboard-dev-local-job")
            stage_files(data, stage, files)
            if args.apply:
                result = subprocess.run(
                    ["/bin/bash", stage / files[0], "--apply"],
                    cwd=stage, env={"HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"},
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=120, check=False,
                )
                if result.returncode != 0:
                    raise ValueError("installer refused")
        print(json.dumps({"ok": True, "status": "installed" if args.apply else "verified"}, separators=(",", ":")))
        return 0
    except (OSError, ValueError, KeyError, EOFError, tarfile.TarError, subprocess.SubprocessError):
        print('{"ok":false,"code":"verification_or_installation_refused"}')
        return 2
    finally:
        os.umask(old_umask)


if __name__ == "__main__":
    sys.exit(main())
