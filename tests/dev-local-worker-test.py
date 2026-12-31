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
sys.path.insert(0,str(ROOT/"common/dev-local"))
from local_worker import LocalJobs,validate_approval,model_transport,operator_review,MODE,AWAITING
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
sys.path.insert(0,{str(ROOT/'common/dev-local')!r})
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
            client=ROOT/"common/dev-local/faceboard-dev-local-job"
            def call(*args,data=None):
                result=subprocess.run([str(client),*args],env=env,input=None if data is None else json.dumps(data).encode(),
                                      stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=6)
                self.assertEqual(result.returncode,0)
                return json.loads(result.stdout)
            self.assertEqual(call("discover"),{"ok":True,"devJobs":True,"mode":MODE})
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
                exe=bin_path/"faceboard-dev-local-job"
                exe.write_bytes(client.read_bytes());exe.chmod(0o755)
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
            for _ in range(100):
                result=call("status",job)
                if result["status"]=="awaiting_review":break
                if result["status"] in {"failed","cancelled","timed_out","interrupted"}:self.fail(result["status"])
                time.sleep(.03)
            self.assertEqual(result,{"ok":True,"jobId":job,"status":"awaiting_review","summary":AWAITING,"prUrl":None})
            self.assertEqual(call("submit",data=req)["jobId"],job)
            self.assertEqual(call("submit",data={**req,"requestId":str(uuid.uuid4())})["code"],"state_limit")
        finally:
            if proc.poll() is None:proc.terminate();proc.wait(10)
            proc.stderr.close()


if __name__=="__main__":unittest.main()
