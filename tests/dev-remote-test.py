#!/usr/bin/env python3
import base64
import importlib.machinery
import importlib.util
import json
import os
import signal
import stat
import struct
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "common/dev-remote"
sys.path.insert(0, str(BASE))
import protocol
from remote_bridge import bridge

loader = importlib.machinery.SourceFileLoader("remote", str(BASE/"faceboard-dev-remote"))
spec = importlib.util.spec_from_loader("remote", loader)
remote = importlib.util.module_from_spec(spec)
loader.exec_module(remote)
KEY = base64.b64encode(struct.pack(">I",11)+b"ssh-ed25519"+struct.pack(">I",32)+b"X"*32).decode()


def fixture_config(path, *, host="fixture.invalid", user="worker", port=2222):
    path.mkdir(mode=0o700, exist_ok=True)
    config = {"version":1,"host":host,"user":user,"port":port}
    (path/"config.json").write_text(json.dumps(config))
    (path/"identity").write_bytes(b"fake key, never used")
    expected = host if port == 22 else f"[{host}]:{port}"
    (path/"known_hosts").write_text(f"{expected} ssh-ed25519 {KEY}\n")
    for name in ("config.json","identity","known_hosts"):
        (path/name).chmod(0o600)


def fixture_request():
    return remote.cli_request(["submit"], json.dumps({"repoAlias":"fixture","task":protocol.FIXTURE_TASK,"requestId":str(uuid.uuid4())}).encode())


class RemoteTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.folder = self.root / "operator"
        fixture_config(self.folder)

    def tearDown(self):
        self.temp.cleanup()

    def test_config_pinned_identity_and_no_inheritance(self):
        args = remote.ssh_command(self.folder)
        self.assertEqual(args[-3:], ["--","fixture.invalid",protocol.MARKER])
        self.assertIn("IdentityAgent=none", args)
        self.assertIn("IdentitiesOnly=yes", args)
        self.assertIn("StrictHostKeyChecking=yes", args)
        self.assertIn("ClearAllForwardings=yes", args)
        self.assertIn("ProxyCommand=none", args)
        self.assertIn("ProxyJump=none", args)
        self.assertIn("ControlPath=none", args)
        self.assertIn("RequestTTY=no", args)
        self.assertIn("GlobalKnownHostsFile=/dev/null", args)
        for name in ("config.json","identity","known_hosts"):
            path = self.folder/name
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                remote.ssh_command(self.folder)
            path.chmod(0o600)
        pin = self.folder/"known_hosts"
        pin.write_text(f"* ssh-ed25519 {KEY}\n")
        with self.assertRaises(ValueError):
            remote.ssh_command(self.folder)
        fixture_config(self.folder)
        config = self.folder/"config.json"
        config.write_text('{"version":1,"host":"-oProxyCommand=evil","user":"worker","port":22}')
        with self.assertRaises(ValueError):
            remote.ssh_command(self.folder)
        fixture_config(self.folder)
        identity = self.folder/"identity"
        identity.unlink()
        identity.symlink_to(pin)
        with self.assertRaises(OSError):
            remote.ssh_command(self.folder)

    def test_schema_bridge_and_output(self):
        calls = []
        def worker(value, path):
            calls.append((value,path))
            return {"version":1,"ok":True,"capabilities":["submit_dev_job","job_status","cancel_job"],"mode":"fixture"}
        req = remote.cli_request(["discover"])
        self.assertEqual(bridge(protocol.encode(req), "rm -rf /", self.root, worker), protocol.unavailable())
        self.assertEqual(bridge(b'{"version":1,"operation":"discover","shell":"anything"}', protocol.MARKER, self.root, worker), protocol.unavailable())
        self.assertEqual(bridge(b'{"version":1,"version":1,"operation":"discover"}', protocol.MARKER, self.root, worker), protocol.unavailable())
        self.assertFalse(calls)
        self.assertTrue(bridge(protocol.encode(req), protocol.MARKER, self.root, worker)["ok"])
        self.assertEqual(len(calls),1)
        with self.assertRaises(ValueError):
            remote.cli_request(["submit"], b'{"repoAlias":"fixture","task":"leak user data","requestId":"0825cc59-f014-4ad0-9e09-951cc0a1ba7d"}')
        value = {"version":1,"ok":True,"job":{"jobId":str(uuid.uuid4()),"repoAlias":"fixture","status":"succeeded",
                                             "summary":"secret fixture output","prUrl":None}}
        with self.assertRaises(ValueError):
            protocol.validate_response(value, fixture_request())
        value["summary"] = "Fixture README changed and verified; no GitHub request."
        value["prUrl"] = "https://github.com/other/project/pull/1"
        with self.assertRaises(ValueError):
            protocol.validate_response(value, fixture_request())

    def test_actual_subprocess_fixture(self):
        # This child validates actual command construction and bounded stdin,
        # then runs the same bridge function with an in-memory fixture worker.
        fake = self.root/"fake-ssh"
        fake.write_text(f"""#!{sys.executable}
import os,sys,json
from pathlib import Path
sys.path.insert(0,{str(BASE)!r})
from protocol import MARKER,encode
from remote_bridge import bridge
assert sys.argv[-1]==MARKER
assert sys.argv[-2]=='fixture.invalid'
assert 'SSH_AUTH_SOCK' not in os.environ
assert 'SECRET_TEST' not in os.environ
def worker(request,path):
 assert request['operation']=='submit_dev_job'
 assert request['task']=='Append the approved fixture README line and verify it.'
 assert request['requestId'] not in sys.argv
 return {{'version':1,'ok':True,'job':{{'jobId':request['requestId'],'repoAlias':request['repoAlias'],'status':'succeeded','summary':'Fixture README changed and verified; no GitHub request.','prUrl':None}}}}
sys.stdout.buffer.write(encode(bridge(sys.stdin.buffer.read(8193),sys.argv[-1],Path('/fixture'),worker)))
""")
        fake.chmod(0o700)
        request = fixture_request()
        old = {k:os.environ.get(k) for k in ("SSH_AUTH_SOCK","SECRET_TEST")}
        os.environ["SSH_AUTH_SOCK"] = "/fixture/agent"
        os.environ["SECRET_TEST"] = "not-a-real-secret"
        try:
            response = remote.exchange(remote.ssh_command(self.folder, str(fake)), request)
        finally:
            for k,v in old.items():
                if v is None: os.environ.pop(k,None)
                else: os.environ[k]=v
        self.assertEqual(protocol.public_response(response), {"ok":True,"jobId":request["requestId"],"status":"succeeded",
                         "summary":"Fixture README changed and verified; no GitHub request.","prUrl":None})

    def test_subprocess_limits(self):
        request = remote.cli_request(["discover"])
        for code in ("import sys;sys.stdout.write('x'*9000)", "import sys;sys.stderr.write('x'*9000)", "import time;time.sleep(2)",
                     "import os,time;os.close(1);os.close(2);time.sleep(2)", "import sys;sys.exit(1)"):
            with self.assertRaises((ValueError,TimeoutError,BrokenPipeError)):
                remote.exchange([sys.executable,"-c",code],request,timeout=.1)


if __name__ == "__main__":
    unittest.main()
