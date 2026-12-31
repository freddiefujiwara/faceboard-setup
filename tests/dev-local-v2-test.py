#!/usr/bin/env python3
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"common/dev-local-v2"))
from local_worker import LocalJobs,validate_approval,model_transport,operator_review,operator_review_diff,operator_publish,MODE,AWAITING,PUBLISHED,approved_request_id
from trial import git,sha,prepare_trial

BASE="# Local trial fixture\n"
EDIT=BASE+"Reviewed documentation.\n"
TASK="Append the approved documentation sentence."


def tool(name,args=None):
    return {"candidates":[{"content":{"role":"model","parts":[{"functionCall":{"name":name,"args":args or {}},"thoughtSignature":"fixture-signature"}]}}]}


def generate():
    responses=iter([tool("read_readme"),tool("replace_readme",{"text":EDIT}),tool("run_checks"),tool("finish")])
    def model(payload,remaining):
        if "FIXTURE_DO_NOT_READ" in json.dumps(payload) or remaining<=0:
            raise AssertionError("unexpected model context")
        return next(responses)
    return model


def request(rid=None,**kwargs):
    return {"version":1,"operation":"submit_dev_job","repoAlias":"trial","task":TASK,"requestId":rid or str(uuid.uuid4()),**kwargs}


def status(job,op="job_status"):
    return {"version":1,"operation":op,"jobId":job}


class LocalWorkerTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.home=self.root/"home";self.home.mkdir(mode=0o700)
        self.src=self.root/"source";self.src.mkdir(mode=0o700)
        self.state=self.root/"state"
        git(self.src,self.home,"init","--initial-branch=main","--template=")
        (self.src/"README.md").write_text(BASE)
        (self.src/"other.txt").write_text("FIXTURE_DO_NOT_READ")
        git(self.src,self.home,"add","--","README.md","other.txt")
        git(self.src,self.home,"commit","-m","Test fixture")
        self.base=sha(git(self.src,self.home,"rev-parse","HEAD"))
        self.approval={"version":1,"mode":MODE,"repoAlias":"trial","repo":"freddiefujiwara/trial-fixture","branch":"main",
                       "baseSha":self.base,"task":TASK,"path":"README.md","allowPublicFetch":True,"allowModelRead":True,"allowModelCost":True}
    def tearDown(self):self.temp.cleanup()

    def prepare(self,state,approval,**kwargs):
        def acquire(repo,home,value,*,cancel):
            self.assertEqual(value["repo"],self.approval["repo"])
            self.assertEqual(value["baseSha"],self.base)
            git(repo,home,"fetch","--depth=1","--no-tags","--no-recurse-submodules","--",
                self.src.as_uri(),"refs/heads/main:refs/heads/source-main",fixture=True,cancel=cancel)
        return prepare_trial(state,approval,acquire=acquire,**kwargs)

    def wait(self,jobs,job):
        for _ in range(500):
            result=jobs.dispatch(status(job))["job"]
            if result["status"] in {"awaiting_review","failed","cancelled","timed_out","interrupted"}: return result
            time.sleep(.02)
        self.fail("job did not finish")

    def publish_fixture(self,job,calls):
        # Use actual independent local Git verification and fake writer only.
        from publish_trial import approved_publish
        fixture=self
        class Remote:
            def __init__(self,repo,token,home):
                fixture.assertEqual(repo,fixture.approval["repo"])
                fixture.assertEqual(token,"FIXTURE_GITHUB_TOKEN")
                self.repo=repo;self.home=home;self.ref=None
            def remote_base(self):return fixture.base
            def branch_lookup(self,branch):return self.ref
            def push(self,checkout,branch,commit):
                calls.append("push")
                fixture.assertEqual(git(checkout,self.home,"show",commit+":README.md").decode(),EDIT)
                self.ref=commit
            def open_or_find_pr(self,branch,commit,base_sha):
                calls.append("pr")
                fixture.assertEqual(branch,"faceboard-job-"+job)
                return "https://github.com/freddiefujiwara/trial-fixture/pull/1"
        def acquire(repo,home,approval,**kwargs):
            git(repo,home,"fetch","--depth=1","--",self.src.as_uri(),"refs/heads/main:refs/heads/source-main",fixture=True)
        def publish(state,approval,result,digest,**kwargs):
            return approved_publish(state,approval,result,digest,acquire=acquire,transport=Remote,**kwargs)
        cred=self.root/"credential"
        cred.mkdir(mode=0o700,exist_ok=True)
        (cred/"token").write_text("FIXTURE_GITHUB_TOKEN");(cred/"token").chmod(0o600)
        digest=operator_review(self.state,self.approval,job)["proposal"]["digest"]
        return operator_publish(self.state,self.approval,job,digest,credential_directory=cred,publish=publish)

    def test_independent_review_publish_receipt_and_idempotency(self):
        import fcntl
        from publish_trial import review_trial
        jobs=LocalJobs(self.state,self.approval,generate=generate(),prepare=self.prepare)
        req=request();job=jobs.dispatch(req)["job"]["jobId"]
        self.assertEqual(self.wait(jobs,job)["status"],"awaiting_review")
        def acquire(repo,home,approval,**kwargs):
            git(repo,home,"fetch","--depth=1","--",self.src.as_uri(),"refs/heads/main:refs/heads/source-main",fixture=True)
        reviewed=operator_review_diff(self.state,self.approval,job,review=lambda *args:review_trial(*args,acquire=acquire))
        self.assertEqual(reviewed["status"],"awaiting_operator_approval")
        self.assertIn("+Reviewed documentation.",reviewed["diff"])
        self.assertNotIn("other.txt",reviewed["diff"])
        self.assertEqual(jobs.dispatch(status(job))["job"]["status"],"awaiting_review")
        digest=reviewed["proposal"]["digest"]
        with self.assertRaises(ValueError):
            operator_publish(self.state,self.approval,job,"f"*64,use_existing_gh_auth=True,publish=lambda *_:self.fail("publish"))
        # Publication lock is independent of long-running worker state lock.
        lock=os.open(self.state/".publication.lock",os.O_CREAT|os.O_RDWR,0o600)
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                operator_publish(self.state,self.approval,job,digest,use_existing_gh_auth=True,publish=lambda *_:self.fail("publish"))
        finally:os.close(lock)
        # Wrong repository URL must not create a receipt or published status.
        with self.assertRaises(ValueError):
            operator_publish(self.state,self.approval,job,digest,use_existing_gh_auth=True,
                             publish=lambda *a,**k:{"ok":True,"prUrl":"https://github.com/other/repo/pull/1"})
        self.assertEqual(jobs.dispatch(status(job))["job"]["status"],"awaiting_review")
        calls=[]
        receipt=self.publish_fixture(job,calls)
        self.assertEqual(calls,["push","pr"])
        self.assertEqual(receipt["proposalDigest"],digest)
        self.assertEqual(receipt["head"],"faceboard-job-"+job)
        self.assertEqual(receipt["baseSha"],self.base)
        path=self.state/"publications"/(job+".json")
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        self.assertEqual(json.loads(path.read_text()),receipt)
        # Existing verified receipt makes retry read-only, even if credential
        # directory is missing; never re-open a PR on repeat.
        self.assertEqual(operator_publish(self.state,self.approval,job,digest,credential_directory=self.root/"missing",
                                          publish=lambda *_:self.fail("repeat write")),receipt)
        for action in ("job_status","cancel_job"):
            view=jobs.dispatch(status(job,action))["job"]
            self.assertEqual(view["status"],"published")
            self.assertEqual(view["repository"],self.approval["repo"])
            self.assertEqual(view["prUrl"],receipt["prUrl"])
            self.assertEqual(view["summary"],PUBLISHED)
        self.assertEqual(jobs.dispatch(req)["job"]["status"],"published")
        self.assertEqual(jobs.dispatch({"version":1,"operation":"submit_approved_dev_job"})["job"]["status"],"published")
        # Operator review metadata remains intact and no model is re-run.
        self.assertEqual(operator_review(self.state,self.approval,job)["proposal"]["digest"],digest)
        restarted=LocalJobs(self.state,self.approval,generate=lambda *_:self.fail("model"))
        self.assertEqual(restarted.dispatch(status(job))["job"]["status"],"published")
        path.write_text(json.dumps({**receipt,"prUrl":"https://github.com/freddiefujiwara/trial-fixture/pull/2"}))
        self.assertEqual(restarted.dispatch(status(job))["code"],"invalid")
        with self.assertRaises(ValueError):
            operator_publish(self.state,self.approval,job,digest,use_existing_gh_auth=True,publish=lambda *_:self.fail("repeat write"))

    def test_parameterless_approved_submit_is_one_shot_and_exact(self):
        from worker import Jobs
        op={"version":1,"operation":"submit_approved_dev_job"}
        fixture=Jobs(self.root/"fixture-state",{"repoAlias":"fixture","task":"fixture"})
        self.assertEqual(fixture.dispatch(op)["code"],"unsupported")
        self.assertNotIn(op["operation"],fixture.dispatch({"version":1,"operation":"discover"})["capabilities"])
        jobs=LocalJobs(self.state,self.approval,generate=generate(),prepare=self.prepare)
        discovery=jobs.dispatch({"version":1,"operation":"discover"})
        self.assertIn(op["operation"],discovery["capabilities"])
        self.assertNotIn(TASK,json.dumps(discovery))
        for invalid in ({**op,"task":TASK},{**op,"repoAlias":"trial"},{**op,"requestId":str(uuid.uuid4())},{**op,"version":True}):
            self.assertFalse(jobs.dispatch(invalid)["ok"])
        self.assertFalse(jobs.jobs)
        # Concurrency shares original dispatch's lock and never spends twice.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as pool:
            results=list(pool.map(lambda _:jobs.dispatch(op),range(8)))
        self.assertTrue(all(r["ok"] for r in results))
        ids={r["job"]["jobId"] for r in results};self.assertEqual(len(ids),1);job=ids.pop()
        rid=approved_request_id(self.approval)
        self.assertEqual(jobs.dispatch(request(rid))["job"]["jobId"],job)
        self.assertEqual(self.wait(jobs,job)["status"],"awaiting_review")
        self.assertEqual(jobs.jobs[job]["requestId"],rid)
        # Cross-language Unicode exact JSON.stringify and UUID rules.
        code="""const h=require('node:crypto').createHash('sha256').update(JSON.stringify(JSON.parse(process.argv[1]))).digest('hex');console.log(h.slice(0,8)+'-'+h.slice(8,12)+'-4'+h.slice(13,16)+'-8'+h.slice(17,20)+'-'+h.slice(20,32));"""
        task='日本語 "quoted" 😀'
        js=subprocess.check_output(["node","-e",code,json.dumps(["trial",task])]).decode().strip()
        self.assertEqual(approved_request_id({**self.approval,"task":task}),js)
        restarted=LocalJobs(self.state,self.approval,generate=lambda *_:self.fail("duplicate model"))
        self.assertEqual(restarted.dispatch(op)["job"]["jobId"],job)
        self.assertEqual(restarted.dispatch(op)["job"]["status"],"awaiting_review")

    def test_real_git_model_artifact_and_one_shot_restart(self):
        jobs=LocalJobs(self.state,self.approval,generate=generate(),prepare=self.prepare)
        self.assertEqual(jobs.dispatch({"version":1,"operation":"discover"})["mode"],MODE)
        self.assertEqual(jobs.dispatch(request(task="unapproved"))["code"],"not_approved")
        self.assertEqual(jobs.dispatch(request(repoAlias="other"))["code"],"not_approved")
        req=request();job=jobs.dispatch(req)["job"]["jobId"]
        self.assertEqual(jobs.dispatch(req)["job"]["jobId"],job)
        self.assertEqual(self.wait(jobs,job)["status"],"awaiting_review")
        self.assertEqual(jobs.dispatch(request())["code"],"state_limit")
        self.assertEqual(jobs.dispatch(status(job))["job"]["summary"],AWAITING)
        self.assertIsNone(jobs.dispatch(status(job))["job"]["prUrl"])
        artifact=self.state/"local-artifacts"/job
        bundle=artifact/(job+".bundle")
        for f in artifact.iterdir(): self.assertEqual(f.stat().st_mode&0o777,0o600)
        review=operator_review(self.state,self.approval,job)
        self.assertEqual(review,json.loads((artifact/"proposal.json").read_text()))
        self.assertEqual(review["bundleSha256"],hashlib.sha256(bundle.read_bytes()).hexdigest())
        # Independently verify actual thin bundle and exact README diff with local Git.
        mirror=self.root/"mirror";mirror.mkdir(mode=0o700)
        git(mirror,self.home,"init","--bare","--template=")
        git(mirror,self.home,"fetch","--",self.src.as_uri(),"refs/heads/main:refs/heads/main",fixture=True)
        git(mirror,self.home,"bundle","verify",str(bundle))
        p=review["proposal"]
        git(mirror,self.home,"fetch","--",str(bundle),"refs/heads/"+p["head"]+":refs/heads/"+p["head"],fixture=True)
        self.assertEqual(git(mirror,self.home,"show",p["commitSha"]+":README.md").decode(),EDIT)
        self.assertEqual(git(mirror,self.home,"diff","--name-only",self.base,p["commitSha"]),b"README.md\n")
        self.assertEqual(sha(git(self.src,self.home,"rev-parse","HEAD")),self.base)
        self.assertEqual(git(self.src,self.home,"show","HEAD:README.md").decode(),BASE)
        restarted=LocalJobs(self.state,self.approval,generate=lambda *_:self.fail("model"),prepare=lambda *_:self.fail("fetch"))
        self.assertEqual(restarted.dispatch(req)["job"]["status"],"awaiting_review")
        self.assertEqual(restarted.dispatch({"version":1,"operation":"submit_approved_dev_job"})["job"]["jobId"],job)
        with self.assertRaises(ValueError):
            LocalJobs(self.state,{**self.approval,"task":"another"},generate=lambda *_:None)
        with self.assertRaises((ValueError,OSError)):
            operator_review(self.state,self.approval,str(uuid.uuid4()))
        bundle.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            operator_review(self.state,self.approval,job)

    def test_approval_cancel_timeout_and_model_private_config(self):
        for k in ("allowPublicFetch","allowModelRead","allowModelCost"):
            with self.assertRaises(Exception):validate_approval({**self.approval,k:False})
        ready=threading.Event()
        def slow(stage,approval,*,generate,cancel):
            (stage/"partial").write_text("fixture")
            ready.set()
            while not cancel():time.sleep(.01)
            raise ValueError("cancelled")
        jobs=LocalJobs(self.state,self.approval,generate=lambda *_:None,prepare=slow)
        req=request();job=jobs.dispatch(req)["job"]["jobId"]
        self.assertTrue(ready.wait(1))
        self.assertEqual(jobs.dispatch(request())["code"],"busy")
        jobs.dispatch(status(job,"cancel_job"))
        self.assertEqual(self.wait(jobs,job)["status"],"cancelled")
        self.assertEqual(list((self.state/"local-artifacts").iterdir()),[])
        jobs=LocalJobs(self.root/"timeout-state",self.approval,generate=lambda *_:None,prepare=slow,timeout=.03)
        job=jobs.dispatch(request())["job"]["jobId"]
        self.assertEqual(self.wait(jobs,job)["status"],"timed_out")
        self.assertEqual(list((self.root/"timeout-state/local-artifacts").iterdir()),[])
        cfg=self.root/"model";cfg.mkdir(mode=0o700)
        (cfg/"model.json").write_text('{"version":1,"model":"gemini-fixture-test"}')
        (cfg/"api-key").write_text("FIXTURE_NOT_A_REAL_KEY")
        for f in cfg.iterdir():f.chmod(0o600)
        self.assertEqual(model_transport(cfg,factory=lambda name,key:(name,key)),("gemini-fixture-test","FIXTURE_NOT_A_REAL_KEY"))
        from model_loop import GeminiTrialTransport, MAX_TRIAL_WIRE, MAX_TRIAL_RESPONSE
        transport=model_transport(cfg)
        self.assertIsInstance(transport,GeminiTrialTransport)
        self.assertEqual((transport.REQUEST_LIMIT,transport.RESPONSE_LIMIT),(MAX_TRIAL_WIRE,MAX_TRIAL_RESPONSE))
        (cfg/"api-key").chmod(0o644)
        with self.assertRaises(ValueError):model_transport(cfg,factory=lambda *_:self.fail("transport"))
        (cfg/"api-key").unlink()
        existing=self.root/"config"/"faceboard";existing.mkdir(parents=True,mode=0o700)
        keyfile=existing/"gemini-key.json";keyfile.write_text('{"apiKey":"FIXTURE_EXISTING_KEY"}');keyfile.chmod(0o600)
        self.assertEqual(model_transport(cfg,factory=lambda name,key:(name,key),use_existing=True,existing_path=keyfile),
                         ("gemini-fixture-test","FIXTURE_EXISTING_KEY"))
        self.assertFalse((cfg/"api-key").exists())
        (cfg/"api-key").write_text("FIXTURE_NOT_A_REAL_KEY");(cfg/"api-key").chmod(0o600)
        with self.assertRaises(ValueError):model_transport(cfg,factory=lambda *_:self.fail("transport"),use_existing=True,existing_path=keyfile)
        (cfg/"api-key").unlink()
        keyfile.chmod(0o644)
        with self.assertRaises(ValueError):model_transport(cfg,factory=lambda *_:self.fail("transport"),use_existing=True,existing_path=keyfile)

    def test_actual_socket_worker_client_with_local_fixture(self):
        # Real worker and CLI IPC, actual Git local fixture, synthetic model.
        # Injection lives only in this CI test child, never in public CLI/API.
        runtime=self.root/"run";runtime.mkdir(mode=0o700)
        sock=runtime/"faceboard-dev-local-jobs.sock"
        testpath=Path(__file__).resolve()
        launcher=self.root/"child.py"
        launcher.write_text(f"""
import os,sys,signal,json
from pathlib import Path
sys.path.insert(0,{str(ROOT/'common/dev-local-v2')!r})
from local_worker import LocalJobs
from worker import serve
from trial import git,prepare_trial
src=Path({str(self.src)!r})
def acquire(repo,home,a,*,cancel):
 git(repo,home,'fetch','--depth=1','--',src.as_uri(),'refs/heads/main:refs/heads/source-main',fixture=True,cancel=cancel)
def prepare(state,a,**kwargs):return prepare_trial(state,a,acquire=acquire,**kwargs)
base={BASE!r};edit={EDIT!r}
def tool(name,args=None):return {{'candidates':[{{'content':{{'role':'model','parts':[{{'functionCall':{{'name':name,'args':args or {{}}}}}}]}}}}]}}
responses=iter([tool('read_readme'),tool('replace_readme',{{'text':edit}}),tool('run_checks'),tool('finish')])
jobs=LocalJobs(Path({str(self.state)!r}),json.loads({json.dumps(self.approval)!r}),generate=lambda *_:next(responses),prepare=prepare)
def stop(*_):raise KeyboardInterrupt
signal.signal(signal.SIGTERM,stop)
try:serve(Path({str(sock)!r}),jobs)
except KeyboardInterrupt:pass
finally:jobs.shutdown()
""")
        env={**os.environ,"XDG_RUNTIME_DIR":str(runtime),"PYTHONDONTWRITEBYTECODE":"1"}
        proc=subprocess.Popen([sys.executable,"-I",str(launcher)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            for _ in range(100):
                if sock.exists() or proc.poll() is not None:break
                time.sleep(.02)
            self.assertTrue(sock.exists(),"worker socket startup failed")
            installhome=self.root/"installed-home";installhome.mkdir(mode=0o700)
            installed=subprocess.run(["node",str(ROOT/"bin/faceboard-setup.mjs"),"dev-local-v2","--apply"],
                                     env={**env,"HOME":str(installhome)},capture_output=True,timeout=15)
            self.assertEqual(installed.returncode,0,installed.stderr)
            client=installhome/".local/bin/faceboard-dev-local-job-v2"
            def call(*args,data=None):
                result=subprocess.run([str(client),*args],env=env,input=b"" if data is None else json.dumps(data).encode(),
                                      stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=6)
                self.assertEqual(result.returncode,0)
                return json.loads(result.stdout)
            self.assertEqual(call("discover"),{"ok":True,"devJobs":True,"mode":MODE,"submitApproved":True})
            for args,raw in ((["submit-approved","extra"],b""),(["submit-approved"],b"{}")):
                bad=subprocess.run([str(client),*args],env=env,input=raw,capture_output=True,timeout=6)
                self.assertEqual(bad.returncode,1)
                self.assertEqual(json.loads(bad.stdout),{"ok":False,"code":"unavailable"})
            self.assertFalse(list(self.state.glob("*.json")))
            approved=call("submit-approved")
            rawhash=hashlib.sha256(json.dumps(["trial",TASK],separators=(",",":")).encode()).hexdigest()
            rid=rawhash[:8]+"-"+rawhash[8:12]+"-4"+rawhash[13:16]+"-8"+rawhash[17:20]+"-"+rawhash[20:32]
            req={"repoAlias":"trial","task":TASK,"requestId":rid}
            self.assertEqual(call("submit",data={**req,"task":"unapproved"})["code"],"not_approved")
            module=os.environ.get("GEMINI_LOCAL_MODULE")
            if module:
                # Actual published adapter code uses a real subprocess helper
                # and the test-only synthetic worker socket/real Git pipeline.
                home=self.root/"adapter-home";home.mkdir()
                bin_path=home/".local/bin";bin_path.mkdir(parents=True)
                for name in ("faceboard-dev-local-job",):
                    exe=bin_path/name;exe.write_bytes(client.read_bytes());exe.chmod(0o755)
                code="""const {devJobClient,permitDevJob}=await import(process.argv[1]);
const task=process.argv[2],args={repoAlias:'trial',task};
if(!permitDevJob('submit_dev_job',args,'trial start '+task))process.exit(1);
const client=devJobClient();if(!await client.discover()||client.mode()!=='local-readme')process.exit(2);
const job=await client.run('submit_dev_job',args);
let status=job;
for(let i=0;i<100&&status.status!=='awaiting_review';i++){
 await new Promise(r=>setTimeout(r,30));status=await client.run('job_status',{jobId:job.jobId});
 if(['failed','cancelled','timed_out','interrupted'].includes(status.status))process.exit(3);
}
if(status.status!=='awaiting_review'||status.prUrl!==null)process.exit(4);
if((await client.run('submit_dev_job',args)).jobId!==job.jobId)process.exit(5);
console.log(JSON.stringify({jobId:job.jobId,status:status.status}));"""
                cross=subprocess.run(["node","--input-type=module","-e",code,Path(module).resolve().as_uri(),TASK],
                                     env={**env,"HOME":str(home)},stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)
                self.assertEqual(cross.returncode,0,"Gemini local helper integration failed")
                job=json.loads(cross.stdout)["jobId"]
            else:
                job=call("submit",data=req)["jobId"]
            self.assertEqual(job,approved["jobId"])
            approved_module=os.environ.get("GEMINI_APPROVED_MODULE")
            if approved_module:
                approved_home=self.root/"approved-adapter-home";approved_home.mkdir(mode=0o700)
                local=approved_home/".local";local.mkdir(mode=0o700)
                bin_path=local/"bin";bin_path.mkdir(mode=0o700)
                exe=bin_path/"faceboard-dev-local-job-v2"
                exe.write_bytes(client.read_bytes());exe.chmod(0o700)
                code="""const {devJobClient,permitDevJob}=await import(process.argv[1]);
if(!permitDevJob('submit_approved_dev_job',{},'承認済みの開発を始めてください。'))process.exit(1);
const client=devJobClient();
if(!await client.discover()||!client.submitApproved()||client.mode()!=='local-readme')process.exit(2);
const job=await client.run('submit_approved_dev_job',{});
if(job.jobId!==process.argv[2])process.exit(3);
if((await client.run('submit_approved_dev_job',{})).jobId!==job.jobId)process.exit(4);
console.log(JSON.stringify({jobId:job.jobId,status:job.status}));"""
                cross=subprocess.run(["node","--input-type=module","-e",code,Path(approved_module).resolve().as_uri(),job],
                                     env={**env,"HOME":str(approved_home)},stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)
                self.assertEqual(cross.returncode,0,"Approved Gemini adapter integration failed")
                self.assertEqual(json.loads(cross.stdout)["jobId"],job)
            self.assertEqual(call("submit-approved")["jobId"],job)
            for _ in range(100):
                result=call("status",job)
                if result["status"]=="awaiting_review":break
                if result["status"] in {"failed","cancelled","timed_out","interrupted"}:self.fail(result["status"])
                time.sleep(.03)
            self.assertEqual(result,{"ok":True,"jobId":job,"status":"awaiting_review","summary":AWAITING,"prUrl":None})
            self.assertEqual(call("submit",data=req)["jobId"],job)
            self.assertEqual(call("submit",data={**req,"requestId":str(uuid.uuid4())})["code"],"state_limit")
            calls=[]
            receipt=self.publish_fixture(job,calls)
            self.assertEqual(calls,["push","pr"])
            published={"ok":True,"jobId":job,"status":"published","summary":PUBLISHED,
                       "repository":self.approval["repo"],"prUrl":receipt["prUrl"]}
            self.assertEqual(call("status",job),published)
            self.assertEqual(call("cancel",job),published)
            self.assertEqual(call("submit",data=req),published)
            self.assertEqual(call("submit-approved"),published)
            if approved_module:
                code="""const {devJobClient}=await import(process.argv[1]);
const client=devJobClient();if(!await client.discover()||!client.submitApproved())process.exit(1);
const r=await client.run('submit_approved_dev_job',{});
if(r.jobId!==process.argv[2]||r.status!=='published'||r.prUrl!=='https://github.com/freddiefujiwara/trial-fixture/pull/1')process.exit(2);
console.log(JSON.stringify({jobId:r.jobId,status:r.status,prUrl:r.prUrl}));"""
                cross=subprocess.run(["node","--input-type=module","-e",code,Path(approved_module).resolve().as_uri(),job],
                                     env={**env,"HOME":str(approved_home)},stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)
                self.assertEqual(cross.returncode,0,"Approved Gemini published receipt integration failed")
                self.assertEqual(json.loads(cross.stdout),{"jobId":job,"status":"published","prUrl":receipt["prUrl"]})
            if module:
                code="""const {devJobClient,permitDevJob}=await import(process.argv[1]);
const id=process.argv[2],args={jobId:id};
if(!permitDevJob('job_status',args,'status '+id))process.exit(1);
const client=devJobClient();if(!await client.discover()||client.mode()!=='local-readme')process.exit(2);
const status=await client.run('job_status',args);
if(status.status!=='published'||status.jobId!==id||status.prUrl!=='https://github.com/freddiefujiwara/trial-fixture/pull/1')process.exit(3);
console.log(JSON.stringify({jobId:status.jobId,status:status.status,prUrl:status.prUrl}));"""
                cross=subprocess.run(["node","--input-type=module","-e",code,Path(module).resolve().as_uri(),job],
                                     env={**env,"HOME":str(home)},stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)
                self.assertEqual(cross.returncode,0,"Gemini published receipt integration failed")
                self.assertEqual(json.loads(cross.stdout),{"jobId":job,"status":"published","prUrl":receipt["prUrl"]})


        finally:
            if proc.poll() is None:proc.terminate();proc.wait(10)
            proc.stderr.close()


if __name__=="__main__":unittest.main()
