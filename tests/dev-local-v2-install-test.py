"""Actual v1/v2 immutable install coexistence, compatibility and verified archive."""
import base64, hashlib, json, os, stat, subprocess, tempfile, time, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
V1=Path(os.environ.get("FACEBOARD_V1_ROOT",str(ROOT)))
def snapshot(paths):
    result={}
    for base in paths:
        entries=[base,*base.rglob("*")] if base.is_dir() else [base]
        for p in entries:
            s=p.lstat()
            result[str(p)]=(s.st_ino,stat.S_IMODE(s.st_mode),p.read_bytes() if p.is_file() else None)
    return result
class Coexistence(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.home=self.root/"home";self.home.mkdir(mode=0o700)
        self.runtime=self.root/"run";self.runtime.mkdir(mode=0o700)
        self.env={**os.environ,"HOME":str(self.home),"XDG_RUNTIME_DIR":str(self.runtime),"npm_config_cache":str(self.root/"npm-cache")}
        self.bin=self.home/".local/bin";self.share=self.home/".local/share"
    def tearDown(self):self.temp.cleanup()
    def call(self,*args,raw=b""):
        return subprocess.run(args,env=self.env,input=raw,capture_output=True,timeout=60)
    def install_v1(self):
        x=self.call("node",str(V1/"bin/faceboard-setup.mjs"),"dev-local","--apply")
        self.assertEqual(x.returncode,0,x.stderr)
        return [self.share/"faceboard-dev-local-v1",self.bin/"faceboard-dev-local-job",self.bin/"faceboard-dev-local-worker"]
    def install_v2(self):
        x=self.call("node",str(ROOT/"bin/faceboard-setup.mjs"),"dev-local-v2","--apply")
        self.assertEqual(x.returncode,0,x.stderr)
    def test_exact_coexistence_verified_archive(self):
        old=self.install_v1();before=snapshot(old)
        self.install_v2();self.install_v2()
        self.assertEqual(snapshot(old),before)
        new=[self.share/"faceboard-dev-local-v2",self.bin/"faceboard-dev-local-worker-v2",self.bin/"faceboard-dev-local-job-v2"]
        after=snapshot(new)
        result=self.call("npm","pack",str(ROOT),"--json","--pack-destination",str(self.root))
        self.assertEqual(result.returncode,0,result.stderr)
        pack=json.loads(result.stdout)[0];archive=self.root/pack["filename"]
        sri="sha512-"+base64.b64encode(hashlib.sha512(archive.read_bytes()).digest()).decode()
        launcher=["/usr/bin/python3","-I","-B",str(ROOT/"common/dev-local/install-verified.py"),"--tarball",str(archive),"--integrity",sri,"--variant","v2"]
        self.assertEqual(json.loads(self.call(*launcher).stdout),{"ok":True,"status":"verified"})
        self.assertEqual(json.loads(self.call(*launcher,"--apply").stdout),{"ok":True,"status":"installed"})
        self.assertEqual(snapshot(old),before);self.assertEqual(snapshot(new),after)
        self.assertFalse((self.home/".config").exists())
        changed=new[0]/"dev-local-v2/local_worker.py";changed.write_text("operator-change")
        self.assertEqual(self.call(*launcher,"--apply").returncode,2)
        self.assertEqual(changed.read_text(),"operator-change")
        self.assertEqual(snapshot(old),before)
    def test_new_helper_old_server_compatibility(self):
        old=self.install_v1();self.install_v2()
        cfg=self.root/"model";cfg.mkdir(mode=0o700)
        (cfg/"model.json").write_text('{"version":1,"model":"gemini-fixture-test"}')
        (cfg/"api-key").write_text("FIXTURE_NOT_A_REAL_KEY")
        approval=self.root/"approval.json"
        approval.write_text(json.dumps({"version":1,"mode":"local-readme","repoAlias":"trial","repo":"freddiefujiwara/trial-fixture","branch":"main","baseSha":"1"*40,"task":"Exact approved README task.","path":"README.md","allowPublicFetch":True,"allowModelRead":True,"allowModelCost":True}))
        for p in [approval,*cfg.iterdir()]:p.chmod(0o600)
        state=self.root/"state";sock=self.runtime/"faceboard-dev-local-jobs.sock"
        args=["--approval",str(approval),"--state",str(state),"--model-directory",str(cfg)]
        proc=subprocess.Popen([str(old[2]),*args],env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            for _ in range(100):
                if sock.exists() or proc.poll() is not None:break
                time.sleep(.02)
            self.assertTrue(sock.exists(),"old real socket startup failed")
            for helper in (old[1],self.bin/"faceboard-dev-local-job-v2"):
                x=self.call(str(helper),"discover")
                self.assertEqual(json.loads(x.stdout),{"ok":True,"devJobs":True,"mode":"local-readme"})
            helper=self.bin/"faceboard-dev-local-job-v2"
            self.assertEqual(json.loads(self.call(str(helper),"submit-approved").stdout),{"ok":False,"code":"unsupported"})
            refused=self.call(str(self.bin/"faceboard-dev-local-worker-v2"),*args)
            self.assertNotEqual(refused.returncode,0)
            self.assertFalse(list(state.glob("*.json")))
            self.assertTrue(sock.exists())
        finally:
            if proc.poll() is None:proc.terminate()
            stdout,stderr=proc.communicate(timeout=10)
            self.assertNotIn(b"FIXTURE_NOT_A_REAL_KEY",stdout+stderr)
if __name__=="__main__":unittest.main()
