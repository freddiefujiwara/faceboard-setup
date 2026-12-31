"""Synthetic errors against actual local job/Git state; no network or secrets."""
import contextlib,io,json,os,sys,tempfile,time,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"common/dev-local-v2"))
from local_worker import LocalJobs,TrialError,ModelError,failure_code,report_failure,MODE
from trial import git,sha,prepare_trial

class FailureTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.home=self.root/"home";self.home.mkdir(mode=0o700)
        self.source=self.root/"source";self.source.mkdir(mode=0o700)
        git(self.source,self.home,"init","--initial-branch=main","--template=")
        (self.source/"README.md").write_text("# Fixture\n")
        git(self.source,self.home,"add","--","README.md")
        git(self.source,self.home,"commit","-m","Fixture")
        self.approval={"version":1,"mode":MODE,"repoAlias":"fixture","repo":"freddiefujiwara/fixture",
                       "branch":"main","baseSha":sha(git(self.source,self.home,"rev-parse","HEAD")),
                       "task":"Reviewed README fixture edit.","path":"README.md","allowPublicFetch":True,
                       "allowModelRead":True,"allowModelCost":True}
    def tearDown(self):self.tmp.cleanup()
    def prepare(self,state,approval,**kwargs):
        def acquire(repo,home,approved,*,cancel):
            git(repo,home,"fetch","--depth=1","--no-tags","--no-recurse-submodules","--",self.source.as_uri(),
                "refs/heads/main:refs/heads/source-main",fixture=True,cancel=cancel)
        return prepare_trial(state,approval,acquire=acquire,**kwargs)
    def invoke_failed(self,name,*,approval=None,generate=lambda *_:None,prepare=None,expected):
        state=self.root/name
        jobs=LocalJobs(state,approval or self.approval,generate=generate,prepare=prepare or self.prepare)
        log=io.StringIO()
        with contextlib.redirect_stderr(log):
            response=jobs.dispatch({"version":1,"operation":"submit_approved_dev_job"})
            self.assertTrue(response["ok"]);job=response["job"]["jobId"]
            for thread in jobs.threads:thread.join(10)
            self.assertTrue(all(not thread.is_alive() for thread in jobs.threads))
        result=jobs.dispatch({"version":1,"operation":"job_status","jobId":job})["job"]
        self.assertEqual(result["status"],"failed")
        self.assertEqual(result["summary"],"README trial failed.")
        self.assertEqual(log.getvalue(),"faceboard-dev-local-failure "+expected+"\n")
        self.assertEqual(list((state/"local-artifacts").iterdir()),[])
        saved=json.loads((state/(job+".json")).read_text())
        self.assertEqual(set(saved),{"jobId","requestId","repoAlias","status","summary","prUrl"})
        self.assertNotIn("SECRET_SENTINEL",log.getvalue()+json.dumps(result)+json.dumps(saved))
        return jobs
    def test_actual_git_stale_base_and_model_failure(self):
        self.invoke_failed("stale",approval={**self.approval,"baseSha":"1"*40},
                           generate=lambda *_:self.fail("model must not run"),expected="stale_base")
        def failing_model(*_):raise ModelError("model_unavailable")
        self.invoke_failed("model",generate=failing_model,expected="model_unavailable")
    def test_unknown_exception_and_payload_never_logged(self):
        cases=[RuntimeError("SECRET_SENTINEL"),TrialError("SECRET_SENTINEL"),
               ModelError("SECRET_SENTINEL"),ModelError("model_unavailable","SECRET_SENTINEL")]
        class Untrusted(TrialError):pass
        cases.append(Untrusted("stale_base"))
        for i,error in enumerate(cases):
            def fail(*_,**__):raise error
            self.invoke_failed("unknown-"+str(i),prepare=fail,expected="internal_error")
        log=io.StringIO()
        with contextlib.redirect_stderr(log):report_failure("SECRET_SENTINEL")
        self.assertEqual(log.getvalue(),"faceboard-dev-local-failure internal_error\n")
    def test_cleanup_failure_uses_fixed_code(self):
        state=self.root/"cleanup"
        jobs=LocalJobs(state,self.approval,generate=lambda *_:None,
                       prepare=lambda *_,**__:(_ for _ in ()).throw(TrialError("git_failed")))
        jobs.remove_artifact=lambda *_:(_ for _ in ()).throw(OSError("SECRET_SENTINEL"))
        log=io.StringIO()
        with contextlib.redirect_stderr(log):
            r=jobs.dispatch({"version":1,"operation":"submit_approved_dev_job"})
            for t in jobs.threads:t.join(10)
        self.assertEqual(log.getvalue(),"faceboard-dev-local-failure cleanup_failed\n")
        self.assertEqual(jobs.dispatch({"version":1,"operation":"job_status","jobId":r["job"]["jobId"]})["job"]["status"],"failed")
if __name__=="__main__":unittest.main()
