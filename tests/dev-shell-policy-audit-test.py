#!/usr/bin/env python3
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]/"common/dev-shell"
sys.path.insert(0,str(BASE))
import policy_audit as audit


class PolicyAuditTest(unittest.TestCase):
    def test_metadata_safe_no_raw_symlink_and_writable(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"profile"
            path.write_bytes(b"synthetic policy not output")
            path.chmod(0o644)
            value=audit.metadata(path,128,owner=os.getuid())
            self.assertEqual(value["state"],"present")
            self.assertEqual(value["sha256"],hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertNotIn("synthetic",json.dumps(value))
            path.chmod(0o666)
            self.assertEqual(audit.metadata(path,128,owner=os.getuid())["state"],"unsafe")
            sym=Path(folder)/"link";sym.symlink_to(path)
            self.assertEqual(audit.metadata(sym,128,owner=os.getuid())["state"],"unsafe")
            self.assertEqual(audit.metadata(Path(folder)/"missing",128)["state"],"missing")

    def test_loaded_fixed_names_unknown_permission(self):
        def read(path,limit):
            self.assertEqual(path,audit.LOADED)
            return b"private unrelated profile (enforce)\nbwrap (enforce)\nunpriv_bwrap (complain)\n"
        self.assertEqual(audit.loaded_profiles(read),{"bwrap":"enforce","unpriv_bwrap":"complain"})
        self.assertEqual(audit.loaded_profiles(lambda *_:b"other (enforce)\n"),{"bwrap":"absent","unpriv_bwrap":"absent"})
        def denied(*_):raise PermissionError
        self.assertEqual(audit.loaded_profiles(denied),{"bwrap":"unknown","unpriv_bwrap":"unknown"})

    def test_actual_audit_entrypoint_no_root(self):
        process=subprocess.run(["/usr/bin/python3","-I","-B",str(BASE/"policy_audit.py")],
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
        self.assertEqual(process.returncode,0)
        self.assertEqual(process.stderr,b"")
        value=json.loads(process.stdout)
        self.assertEqual(set(value),{"version","bwrap","kernel","packages","profiles","profileMatch","loaded"})
        self.assertEqual(set(value["packages"]),set(audit.PACKAGES))
        self.assertEqual(set(value["profiles"]),set(audit.PROFILE_PATHS))
        self.assertEqual(set(value["loaded"]),{"bwrap","unpriv_bwrap"})
        self.assertNotIn("/usr/",process.stdout.decode())
        self.assertNotIn("/home/",process.stdout.decode())


if __name__=="__main__":unittest.main()
