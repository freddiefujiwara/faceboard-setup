"""An exact installed v2 helper retains its bytes and controls a v3 worker.
No real model request, GitHub publication, or credential use."""
import base64, hashlib, json, os, stat, subprocess, tempfile, time, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
V2=Path(os.environ.get("FACEBOARD_V2_ROOT",str(ROOT)))
def snapshot(paths):
    out={}
    for root in paths:
        for path in [root,*root.rglob("*")] if root.is_dir() else [root]:
            p=path.lstat()
            out[str(path)]=(p.st_ino,stat.S_IMODE(p.st_mode),path.read_bytes() if path.is_file() else None)
    return out

class Migration(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.dir=Path(self.temp.name)
        self.home=self.dir/"home";self.home.mkdir(mode=0o700)
        self.runtime=self.dir/"run";self.runtime.mkdir(mode=0o700)
        self.bin=self.home/".local/bin";self.share=self.home/".local/share"
        self.socket=self.runtime/"faceboard-dev-local-jobs.sock"
        self.env={**os.environ,"HOME":str(self.home),"XDG_RUNTIME_DIR":str(self.runtime),
                  "npm_config_cache":str(self.dir/"npm-cache")}
    def tearDown(self):self.temp.cleanup()
    def run_cmd(self,*args):
        return subprocess.run(args,env=self.env,input=b"",capture_output=True,timeout=60)
    def install(self):
        old=self.run_cmd("node",str(V2/"bin/faceboard-setup.mjs"),"dev-local-v2","--apply")
        self.assertEqual(old.returncode,0,old.stderr)
        self.old=[self.share/"faceboard-dev-local-v2",self.bin/"faceboard-dev-local-worker-v2",
                  self.bin/"faceboard-dev-local-job-v2"]
        self.before=snapshot(self.old)
        for _ in range(2):
            result=self.run_cmd("node",str(ROOT/"bin/faceboard-setup.mjs"),"dev-local-v3","--apply")
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(snapshot(self.old),self.before)
        self.worker=self.bin/"faceboard-dev-local-worker-v3"
        self.bundle=self.share/"faceboard-dev-local-v3"
        self.helper=self.old[2]
    def test_verified_archive_and_immutable_coexistence(self):
        dry=self.run_cmd("node",str(ROOT/"bin/faceboard-setup.mjs"),"dev-local-v3")
        self.assertEqual(dry.returncode,0);self.assertFalse(self.share.exists())
        self.install()
        new=[self.bundle,self.worker];after=snapshot(new)
        pack=self.run_cmd("npm","pack",str(ROOT),"--json","--pack-destination",str(self.dir))
        self.assertEqual(pack.returncode,0,pack.stderr)
        archive=self.dir/json.loads(pack.stdout)[0]["filename"]
        sri="sha512-"+base64.b64encode(hashlib.sha512(archive.read_bytes()).digest()).decode()
        launcher=["/usr/bin/python3","-I","-B",str(ROOT/"common/dev-local/install-verified.py"),
                  "--tarball",str(archive),"--integrity",sri,"--variant","v3"]
        self.assertEqual(json.loads(self.run_cmd(*launcher).stdout),{"ok":True,"status":"verified"})
        self.assertEqual(json.loads(self.run_cmd(*launcher,"--apply").stdout),{"ok":True,"status":"installed"})
        self.assertEqual(snapshot(self.old),self.before)
        self.assertEqual(snapshot(new),after)
        self.assertFalse((self.home/".config").exists())
        modified=self.bundle/"dev-local-v2/local_worker.py";modified.write_text("operator data")
        self.assertEqual(self.run_cmd(*launcher,"--apply").returncode,2)
        self.assertEqual(modified.read_text(),"operator data");self.assertEqual(snapshot(self.old),self.before)
    def test_exact_v2_client_to_v3_socket_larger_readme(self):
        self.install()
        # Fixture-only worker harness imports the exact installed v3 code.
        # The production wrapper is independently checked below for review.
        script=r'''
import json,sys,signal
from pathlib import Path
root,bundle,sock=map(Path,sys.argv[1:])
sys.path.insert(0,str(bundle/"dev-local-v2"))
from local_worker import LocalJobs,serve
from trial import git,sha,prepare_trial
source=root/"repo";source.mkdir(mode=0o700)
home=root/"git-home";home.mkdir(mode=0o700)
git(source,home,"init","--initial-branch=main","--template=")
base="# Large README\n" + ("Description line for a public example.\n"*275)
assert 8192<len(base.encode())<16384
edit=base+"\nApproved fixture addition.\n"
(source/"README.md").write_text(base)
(source/"private-fixture.txt").write_text("FIXTURE_SECRET_DO_NOT_READ")
git(source,home,"add","--","README.md","private-fixture.txt")
git(source,home,"commit","-m","Fixture")
a={"version":1,"mode":"local-readme","repoAlias":"trial","repo":"freddiefujiwara/fixture","branch":"main",
"baseSha":sha(git(source,home,"rev-parse","HEAD")),"task":"Append approved fixture addition.","path":"README.md",
"allowPublicFetch":True,"allowModelRead":True,"allowModelCost":True}
p=root/"approval.json";p.write_text(json.dumps(a));p.chmod(0o600)
def tool(name,args={}):
 return {"candidates":[{"content":{"role":"model","parts":[{"functionCall":{"name":name,"args":args}}]}}]}
responses=iter([tool("read_readme"),tool("replace_readme",{"text":edit}),tool("run_checks"),tool("finish")])
def model(payload,remaining):
 assert remaining>0 and "FIXTURE_SECRET_DO_NOT_READ" not in json.dumps(payload)
 return next(responses)
def prepare(state,approval,**kw):
 def acquire(repo,h,approved,*,cancel):
  git(repo,h,"fetch","--depth=1","--",source.as_uri(),"refs/heads/main:refs/heads/source-main",fixture=True,cancel=cancel)
 return prepare_trial(state,approval,acquire=acquire,**kw)
jobs=LocalJobs(root/"state",a,generate=model,prepare=prepare)
def stop(*_):raise KeyboardInterrupt
signal.signal(signal.SIGTERM,stop)
try:serve(sock,jobs)
except KeyboardInterrupt:pass
finally:jobs.shutdown()
'''
        p=subprocess.Popen(["/usr/bin/python3","-I","-B","-c",script,str(self.dir),str(self.bundle),str(self.socket)],
                           env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            for _ in range(300):
                if self.socket.exists() or p.poll() is not None:break
                time.sleep(.02)
            self.assertTrue(self.socket.exists(),"fixture socket failed")
            discover=self.run_cmd(str(self.helper),"discover")
            self.assertEqual(json.loads(discover.stdout),{"ok":True,"devJobs":True,"mode":"local-readme","submitApproved":True})
            receipt=json.loads(self.run_cmd(str(self.helper),"submit-approved").stdout)
            job=receipt["jobId"]
            for _ in range(300):
                result=json.loads(self.run_cmd(str(self.helper),"status",job).stdout)
                if result["status"] not in ("queued","running"):break
                time.sleep(.02)
            self.assertEqual(result["status"],"awaiting_review")
            self.assertEqual(json.loads(self.run_cmd(str(self.helper),"submit-approved").stdout)["jobId"],job)
            review=self.run_cmd(str(self.worker),"review",job,"--state",str(self.dir/"state"),"--approval",str(self.dir/"approval.json"))
            self.assertEqual(review.returncode,0,review.stderr)
            self.assertEqual(json.loads(review.stdout)["status"],"awaiting_operator_review")
            self.assertFalse((self.dir/"state"/"publications").exists())
            self.assertEqual(snapshot(self.old),self.before)
        finally:
            if p.poll() is None:p.terminate()
            stdout,stderr=p.communicate(timeout=15)
            self.assertNotIn(b"FIXTURE_SECRET_DO_NOT_READ",stdout+stderr)
            self.assertEqual(p.returncode,0,stderr)
if __name__=="__main__":unittest.main()
