#!/usr/bin/env python3
"""Real npm archive/consumer staging; no network, credentials, or services."""
import base64
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "common/dev-local/install-verified.py"


def integrity(path):
    return "sha512-" + base64.b64encode(hashlib.sha512(path.read_bytes()).digest()).decode("ascii")


class VerifiedInstallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="faceboard-verified-test-")
        cls.root = Path(cls.temp.name)
        cls.archive_dir = cls.root / "archives"
        cls.archive_dir.mkdir()
        cls.env = {**os.environ, "npm_config_cache": str(cls.root / "npm-cache")}
        old = os.umask(0o002)
        try:
            result = subprocess.run(["npm", "pack", "--json", "--pack-destination", str(cls.archive_dir)],
                                    cwd=ROOT, env=cls.env, check=True, capture_output=True, timeout=60)
            package = json.loads(result.stdout)[0]
            cls.archive = cls.archive_dir / package["filename"]
            cls.sri = package["integrity"]
            assert integrity(cls.archive) == cls.sri
            consumer = cls.root / "consumer"
            consumer.mkdir()
            subprocess.run(["npm", "install", "--prefix", str(consumer), "--omit=dev", "--ignore-scripts",
                            "--no-audit", "--no-fund", str(cls.archive)], cwd=ROOT, env=cls.env,
                           check=True, capture_output=True, timeout=60)
            cls.package = consumer / "node_modules/faceboard-setup"
        finally:
            os.umask(old)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def home(self, name):
        home = self.root / name
        home.mkdir(mode=0o700)
        return home

    def invoke(self, home, archive=None, sri=None, *, apply=False, launcher=LAUNCHER):
        args = ["/usr/bin/python3", "-I", "-B", str(launcher), "--tarball", str(archive or self.archive),
                "--integrity", sri or self.sri]
        if apply:
            args.append("--apply")
        return subprocess.run(args, env={**self.env, "HOME": str(home)}, capture_output=True, timeout=20)

    def assert_refused(self, result, home):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"ok": False, "code": "verification_or_installation_refused"})
        self.assertEqual(list(home.iterdir()), [])

    def test_actual_consumer_umask_002_source_untouched(self):
        self.assertNotEqual(os.getuid(), 0, "must run as an unprivileged operator")
        # Some npm versions normalize package modes despite umask 002. Force
        # the group-write bits in this isolated consumer fixture if necessary
        # to reproduce the actual device's observed package mode.
        module_dir = self.package / "common/dev-local"
        module = module_dir / "local_worker.py"
        module_dir.chmod(0o775)
        module.chmod(0o664)
        mode_before = (stat.S_IMODE(module_dir.stat().st_mode), stat.S_IMODE(module.stat().st_mode))
        original = module.read_bytes()
        home = self.home("consumer-home")
        result = subprocess.run(["node", str(self.package/"bin/faceboard-setup.mjs"), "dev-local", "--apply"],
                                env={**self.env, "HOME":str(home)}, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(list(home.iterdir()), [])
        verified = self.invoke(home)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        self.assertEqual(json.loads(verified.stdout), {"ok":True,"status":"verified"})
        self.assertEqual(list(home.iterdir()), [])
        installed = self.invoke(home, apply=True)
        self.assertEqual(installed.returncode, 0, installed.stderr)
        self.assertEqual(json.loads(installed.stdout), {"ok":True,"status":"installed"})
        self.assertEqual(self.invoke(home, apply=True).returncode, 0)
        self.assertEqual((stat.S_IMODE(module_dir.stat().st_mode), stat.S_IMODE(module.stat().st_mode)), mode_before)
        self.assertEqual(module.read_bytes(), original)
        self.assertEqual(sorted(p.name for p in home.iterdir()), [".local"])
        self.assertFalse((home/".config").exists())
        worker = home/".local/bin/faceboard-dev-local-worker"
        result = subprocess.run([str(worker), "--help"], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"--approval", result.stdout)
        # Existing immutable content is never modified on conflict.
        changed = home/".local/share/faceboard-dev-local-v1/dev-local/local_worker.py"
        changed.write_text("# operator conflict\n")
        self.assertEqual(self.invoke(home, apply=True).returncode, 2)
        self.assertEqual(changed.read_text(), "# operator conflict\n")
        self.assertEqual(stat.S_IMODE(changed.stat().st_mode), 0o600)
        self.assertEqual(list(home.glob(".faceboard-verified-*")), [])

    def test_tampered_archive_path_and_launcher_refused(self):
        home = self.home("tampered-home")
        tampered = self.root/"tampered.tgz"
        tampered.write_bytes(self.archive.read_bytes()+b"x")
        self.assert_refused(self.invoke(home,tampered,apply=True),home)
        self.assert_refused(self.invoke(home,sri="sha512-not-real",apply=True),home)
        linked = self.root/"linked.tgz"
        linked.symlink_to(self.archive)
        self.assert_refused(self.invoke(home,linked,apply=True),home)
        linked.unlink()
        linked.hardlink_to(self.archive)
        self.assert_refused(self.invoke(home,linked,apply=True),home)
        linked.unlink()
        launcher_dir = self.root/"unsafe-source"
        launcher_dir.mkdir(mode=0o700)
        launcher = launcher_dir/"install-verified.py"
        shutil.copyfile(LAUNCHER, launcher);launcher.chmod(0o664)
        self.assert_refused(self.invoke(home,launcher=launcher,apply=True),home)
        launcher.chmod(0o600);launcher_dir.chmod(0o770)
        self.assert_refused(self.invoke(home,launcher=launcher,apply=True),home)
        launcher_dir.chmod(0o700)
        symlink = launcher_dir/"linked.py";symlink.symlink_to(launcher)
        self.assert_refused(self.invoke(home,launcher=symlink,apply=True),home)
        symlink.unlink()
        symlink.hardlink_to(launcher)
        self.assert_refused(self.invoke(home,launcher=symlink,apply=True),home)

    def test_strict_archive_entry_rejection_even_with_matching_sri(self):
        home = self.home("archive-entry-home")
        for case in ("symlink","hardlink","traversal","duplicate","absolute"):
            with self.subTest(case=case):
                malformed = self.root/(case+".tgz")
                with tarfile.open(self.archive, "r:gz") as original, tarfile.open(malformed,"w:gz") as output:
                    for member in original:
                        output.addfile(member,original.extractfile(member) if member.isfile() else None)
                    extra = tarfile.TarInfo("package/other")
                    if case == "symlink":
                        extra.type=tarfile.SYMTYPE;extra.linkname="/etc/passwd"
                    elif case == "hardlink":
                        extra.type=tarfile.LNKTYPE;extra.linkname="package/common/dev-local/install.sh"
                    elif case == "traversal": extra.name="package/../escape"
                    elif case == "duplicate": extra.name="package/common/dev-local/install.sh"
                    elif case == "absolute": extra.name="/escape"
                    output.addfile(extra,io.BytesIO(b""))
                self.assert_refused(self.invoke(home,malformed,integrity(malformed),apply=True),home)
        self.assertFalse((self.root/"escape").exists())

    def test_unsafe_destination_not_chmodded(self):
        home = self.home("unsafe-target-home")
        local = home/".local";local.mkdir(mode=0o700)
        bin_path = local/"bin";bin_path.mkdir(mode=0o700);bin_path.chmod(0o775)
        result = self.invoke(home,apply=True)
        self.assertEqual(result.returncode,2)
        self.assertEqual(stat.S_IMODE(bin_path.stat().st_mode),0o775)
        self.assertEqual(list(bin_path.iterdir()),[])
        self.assertEqual(list(home.glob(".faceboard-verified-*")),[])


if __name__ == "__main__":
    unittest.main()
