#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]/"common/dev-shell"
sys.path.insert(0,str(BASE))
import probe


class ShellProbeTest(unittest.TestCase):
    def test_classification_fixed_no_raw(self):
        cases=[
            (0,b'{"ok":true}\n',b"","available"),
            (0,b'{"ok":true}\n',b"unexpected","isolation_failed"),
            (0,b"secret",b"","isolation_failed"),
            (1,b"",b"bwrap: loopback: Failed to create NETLINK_ROUTE socket: Operation not permitted","loopback_denied"),
            (1,b"",b"bwrap: Failed RTM_NEWADDR: Operation not permitted","loopback_denied"),
            (1,b"",b"bwrap: No permissions to create new namespace","namespace_denied"),
            (1,b"",b"bwrap: Creating new namespace failed: Operation not permitted","namespace_denied"),
            (42,b"",b"","isolation_namespace_failed"),
            (45,b"",b"","isolation_mount_failed"),
            (1,b"",b"arbitrary private diagnostic","isolation_failed")
        ]
        for rc,out,err,expected in cases:
            self.assertEqual(probe.classify(rc,out,err),expected)

    def test_fixed_command_and_dependency_booleans(self):
        seen=[]
        def run(command,payload):
            seen.append(command)
            self.assertEqual(command[:7],["/usr/bin/prlimit","--as=1073741824","--cpu=10","--fsize=1048576","--nofile=64","--","/usr/bin/bwrap"])
            self.assertIn("--unshare-all",command)
            self.assertIn("--clearenv",command)
            self.assertIn(["--setenv","PWD","/work"],[command[i:i+3] for i in range(len(command)-2)])
            self.assertIn("--remount-ro",command)
            self.assertNotIn("/etc",command)
            self.assertNotIn("--share-net",command)
            self.assertEqual(set(payload),{"version","namespaces","marker"})
            work=Path(command[command.index("--bind")+1])
            self.assertEqual((work/"probe-marker").read_text(),payload["marker"])
            self.assertEqual([p.name for p in work.iterdir()],["probe-marker"])
            self.assertEqual(payload["namespaces"],{"user":1,"pid":2,"net":3})
            return "available"
        args={"check":lambda _:True,"namespace":lambda:{"user":1,"pid":2,"net":3},"run":run,"apparmor":lambda:"restricted","uid":lambda:1000}
        result=probe.run_probe(**args)
        self.assertEqual(result,{"version":1,"ready":True,"code":"available","apparmor":"restricted",
                                 "dependencies":{"bwrap":True,"git":True,"prlimit":True,"python3":True}})
        self.assertFalse(Path(seen[0][seen[0].index("--bind")+1]).exists())
        args["check"]=lambda path:path!="/usr/bin/bwrap"
        args["run"]=lambda *_:self.fail("dependency denial executed sandbox")
        result=probe.run_probe(**args)
        self.assertFalse(result["ready"]);self.assertEqual(result["code"],"missing_dependencies")
        self.assertEqual(result["dependencies"],{"bwrap":False,"git":True,"prlimit":True,"python3":True})
        args["uid"]=lambda:0
        self.assertEqual(probe.run_probe(**args)["code"],"unprivileged_required")

    def test_bounded_process_and_adapter_denial(self):
        payload={"version":1,"namespaces":probe.host_namespaces(),"marker":"fixture"}
        self.assertEqual(probe.execute([sys.executable,"-c","import time;time.sleep(2)"],payload,timeout=.05),"timeout")
        self.assertEqual(probe.execute([sys.executable,"-c","print('x'*5000)"],payload),"isolation_failed")
        # Direct invocation outside bwrap must fail at actual namespace
        # comparison, before reading even the disposable work marker.
        result=subprocess.run(["/usr/bin/python3","-I",str(BASE/"probe-adapter.py")],
                              input=json.dumps(payload).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)
        self.assertEqual(result.returncode,42)
        self.assertEqual(result.stdout,b"")
        self.assertEqual(result.stderr,b"")

    def test_actual_bwrap_probe(self):
        # Required on real Linux CI, not a mock/skip. A host denying namespaces
        # must fail this test rather than be described as available.
        result=subprocess.run(["/usr/bin/python3","-I","-B",str(BASE/"probe.py")],
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
        value=json.loads(result.stdout)
        self.assertEqual(set(value),{"version","ready","code","apparmor","dependencies"})
        self.assertEqual(value["version"],1)
        self.assertIn(value["apparmor"],{"restricted","unrestricted","unknown"})
        self.assertEqual(value["dependencies"],{"bwrap":True,"git":True,"prlimit":True,"python3":True})
        self.assertEqual(result.stderr,b"")
        # The positive runner MUST demonstrate isolation. A separate target-OS
        # diagnostic job may prove a real namespace denial is reported safely,
        # but may never convert it into a ready/successful isolation result.
        if os.environ.get("FACEBOARD_PROBE_TARGET_DIAGNOSTIC")=="1" and not value["ready"]:
            self.assertEqual(result.returncode,1)
            self.assertIn(value["code"],{"namespace_denied","loopback_denied"})
            print("Target host denied real isolation; readiness is false.")
        else:
            self.assertEqual(result.returncode,0,value["code"])
            self.assertEqual(value["code"],"available")
            self.assertTrue(value["ready"])


if __name__=="__main__":unittest.main()
