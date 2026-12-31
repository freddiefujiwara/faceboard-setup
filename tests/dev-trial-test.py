import json
import io
from contextlib import redirect_stdout
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"common/dev-trial"))
from trial import *
from pr_contract import validate

BASE="# Trial fixture\n"
EDIT=BASE+"Reviewed fixture documentation.\n"
def tool(name,args=None,sig="opaque-signature"):
    return {"candidates":[{"content":{"role":"model","parts":[{"functionCall":{"name":name,"args":args or {}},"thoughtSignature":sig}]}}]}

class TrialTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.home=self.root/"home";self.home.mkdir(mode=0o700)
        self.src=self.root/"source";self.src.mkdir(mode=0o700)
        self.state=self.root/"state";self.state.mkdir(mode=0o700)
        git(self.src,self.home,"init","--initial-branch=main","--template=")
        (self.src/"README.md").write_text(BASE)
        (self.src/"private-placeholder.txt").write_text("FIXTURE_NOT_FOR_MODEL")
        git(self.src,self.home,"add","--","README.md","private-placeholder.txt")
        git(self.src,self.home,"commit","-m","Local test fixture")
        self.base=sha(git(self.src,self.home,"rev-parse","HEAD"))
        self.a={"version":1,"repo":"freddiefujiwara/trial-fixture","branch":"main","baseSha":self.base,
                "jobId":str(uuid.uuid4()),"task":"Append a reviewed sentence.","path":"README.md",
                "allowPublicFetch":True,"allowModelRead":True}
    def tearDown(self):self.temp.cleanup()
    def acquire(self,repo,home,a,**kwargs):
        self.assertEqual(a,self.a)
        git(repo,home,"fetch","--depth=1","--no-tags","--no-recurse-submodules","--no-write-fetch-head",
            "--",self.src.as_uri(),"refs/heads/main:refs/heads/source-main",fixture=True)
    def generate(self,responses):
        responses=iter(responses)
        def model(payload,remaining):
            text=json.dumps(payload)
            self.assertNotIn("FIXTURE_NOT_FOR_MODEL",text)
            self.assertGreater(remaining,0)
            if len(payload["contents"])>1:
                self.assertEqual(payload["contents"][1]["parts"][0]["thoughtSignature"],"opaque-signature")
            return next(responses)
        return model
    def test_operator_cli_dry_run_and_private_config(self):
        from run_trial import main
        approval=self.root/"approval.json";approval.write_text(json.dumps(self.a));approval.chmod(0o600)
        args=["--approval",str(approval),"--state",str(self.state)]
        out=io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(args,prepare=lambda *_:self.fail("prepare"),transport=lambda *_:self.fail("network")),0)
        self.assertEqual(json.loads(out.getvalue())["status"],"dry_run")
        model=self.root/"model";model.mkdir(mode=0o700)
        (model/"model.json").write_text('{"version":1,"model":"gemini-2.5-flash"}')
        (model/"api-key").write_text("FIXTURE_KEY_NOT_REAL")
        for f in model.iterdir():f.chmod(0o600)
        def transport(name,key):
            self.assertEqual(name,"gemini-2.5-flash");self.assertEqual(key,"FIXTURE_KEY_NOT_REAL")
            return self.generate([tool("read_readme"),tool("replace_readme",{"text":EDIT}),tool("run_checks"),tool("finish")])
        def prepare(state,approval,generate):return prepare_trial(state,approval,generate=generate,acquire=self.acquire)
        out=io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main([*args,"--apply","--model-directory",str(model)],prepare=prepare,transport=transport),0)
        self.assertEqual(json.loads(out.getvalue())["status"],"awaiting_operator_review")
        self.assertNotIn("FIXTURE_KEY_NOT_REAL",out.getvalue())
        (model/"api-key").chmod(0o644)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([*args,"--apply","--model-directory",str(model)],prepare=lambda *_:self.fail("prepare"),transport=lambda *_:self.fail("network")),1)

    def test_actual_local_git_bundle_and_source_unchanged(self):
        model=self.generate([tool("read_readme"),tool("replace_readme",{"text":EDIT}),tool("run_checks"),tool("finish")])
        r=prepare_trial(self.state,self.a,generate=model,acquire=self.acquire)
        p=r["proposal"]
        self.assertEqual(r["status"],"awaiting_operator_review")
        self.assertIsNone(r["prUrl"])
        self.assertEqual(p["baseSha"],self.base)
        self.assertEqual(p["changedPaths"],["README.md"])
        self.assertEqual(p["repository"],self.a["repo"])
        self.assertTrue(validate(p,p["digest"],registered_repo=self.a["repo"],actual_base=self.base,
                                 actual_commit=p["commitSha"],actual_paths=["README.md"],actual_tests=True)["ok"])
        artifact=self.state/(self.a["jobId"]+".bundle")
        self.assertEqual(artifact.stat().st_mode&0o777,0o600)
        self.assertEqual(r["bundleSha256"],hashlib.sha256(artifact.read_bytes()).hexdigest())
        # Fresh local checkout independently fetches base then thin bundle. Source never changed.
        mirror=self.root/"mirror";mirror.mkdir(mode=0o700)
        git(mirror,self.home,"init","--bare","--template=")
        git(mirror,self.home,"fetch","--",self.src.as_uri(),"refs/heads/main:refs/heads/main",fixture=True)
        git(mirror,self.home,"bundle","verify",str(artifact))
        git(mirror,self.home,"fetch","--",str(artifact),"refs/heads/"+p["head"]+":refs/heads/"+p["head"],fixture=True)
        self.assertEqual(git(mirror,self.home,"show",p["commitSha"]+":README.md").decode(),EDIT)
        self.assertEqual(git(mirror,self.home,"diff","--name-only",self.base,p["commitSha"]),b"README.md\n")
        self.assertEqual(git(self.src,self.home,"show","HEAD:README.md").decode(),BASE)
        self.assertEqual(sha(git(self.src,self.home,"rev-parse","HEAD")),self.base)
        self.assertEqual(git(self.src,self.home,"status","--porcelain"),b"")
        with self.assertRaisesRegex(TrialError,"job_exists"):
            prepare_trial(self.state,self.a,generate=model,acquire=self.acquire)
    def set_large_base(self, text):
        (self.src/"README.md").write_text(text,encoding="utf-8")
        git(self.src,self.home,"add","--","README.md")
        git(self.src,self.home,"commit","-m","Large README fixture")
        self.base=sha(git(self.src,self.home,"rev-parse","HEAD"))
        self.a["baseSha"]=self.base

    def assert_large_bundle(self, original, candidate, result):
        self.assertEqual(result["status"],"awaiting_operator_review")
        self.assertIsNone(result["prUrl"])
        proposal=result["proposal"]
        self.assertEqual(proposal["baseSha"],self.base)
        self.assertEqual(proposal["changedPaths"],["README.md"])
        artifact=self.state/(self.a["jobId"]+".bundle")
        mirror=self.root/"large-mirror";mirror.mkdir(mode=0o700)
        git(mirror,self.home,"init","--bare","--template=")
        git(mirror,self.home,"fetch","--",self.src.as_uri(),"refs/heads/main:refs/heads/main",fixture=True)
        git(mirror,self.home,"bundle","verify",str(artifact))
        git(mirror,self.home,"fetch","--",str(artifact),"refs/heads/"+proposal["head"]+":refs/heads/"+proposal["head"],fixture=True)
        self.assertEqual(git(mirror,self.home,"show",proposal["commitSha"]+":README.md"),candidate.encode())
        self.assertEqual(git(mirror,self.home,"diff","--name-only",self.base,proposal["commitSha"]),b"README.md\n")
        self.assertEqual(git(self.src,self.home,"show","HEAD:README.md"),original.encode())
        self.assertEqual(git(self.src,self.home,"status","--porcelain"),b"")
        self.assertEqual(artifact.stat().st_mode&0o777,0o600)

    def test_actual_10832_byte_readme_fixture_edit(self):
        # Exact size of the public Gemini README motivating the new limit;
        # keep test data independent of actual repo content.
        line="Public fixture documentation and setup instructions.\n"
        text=(line*300)[:10831]+"\n"
        self.assertEqual(len(text.encode()),10832)
        self.set_large_base(text)
        edit=text+"Reviewed documentation note.\n"
        result=prepare_trial(self.state,self.a,generate=self.generate([
            tool("read_readme"),tool("replace_readme",{"text":edit}),tool("run_checks"),tool("finish")]),acquire=self.acquire)
        self.assert_large_bundle(text,edit,result)

    def test_exact_16k_utf8_boundary_and_eight_steps_with_escaped_history(self):
        # Two-byte UTF-8 characters expand to six bytes in ensure_ascii
        # wire JSON. Repeated read/replace across all eight permitted steps
        # must fit the bounded trial history, not the old 64 KiB default.
        original="é"*8191+"x\n"
        self.assertEqual(len(original.encode()),MAX_README)
        self.set_large_base(original)
        edits=[original[:-2]+c+"\n" for c in "abc"]
        seen=[]
        responses=iter([tool("read_readme"),tool("replace_readme",{"text":edits[0]}),
            tool("read_readme"),tool("replace_readme",{"text":edits[1]}),
            tool("read_readme"),tool("replace_readme",{"text":edits[2]}),
            tool("run_checks"),tool("finish")])
        def generate(payload,remaining):
            encoded=wire(payload,MAX_TRIAL_WIRE)
            seen.append(len(encoded))
            self.assertNotIn(b"FIXTURE_NOT_FOR_MODEL",encoded)
            self.assertEqual(payload["generationConfig"],{"maxOutputTokens":8192,"candidateCount":1})
            self.assertGreater(remaining,0)
            self.assertEqual({x["name"] for x in payload["tools"][0]["functionDeclarations"]},
                             {"read_readme","replace_readme","run_checks","finish"})
            if len(payload["contents"])>1:
                self.assertEqual(payload["contents"][1]["parts"][0]["thoughtSignature"],"opaque-signature")
            return next(responses)
        result=prepare_trial(self.state,self.a,generate=generate,acquire=self.acquire)
        self.assertEqual(len(seen),MAX_STEPS)
        self.assertGreater(max(seen),MAX_TRIAL_RESPONSE)
        self.assertLessEqual(max(seen),MAX_TRIAL_WIRE)
        self.assert_large_bundle(original,edits[-1],result)

    def test_over_limit_source_rejected_before_model_and_candidate_refused(self):
        over="x"*MAX_README+"\n"
        self.assertEqual(len(over.encode()),MAX_README+1)
        self.set_large_base(over)
        with self.assertRaisesRegex(TrialError,"^readme_limit$"):
            prepare_trial(self.state,self.a,generate=lambda *_:self.fail("model invoked"),acquire=self.acquire)
        self.assertEqual(list(self.state.iterdir()),[])
        self.set_large_base(BASE)
        with self.assertRaisesRegex(TrialError,"^tool_denied$"):
            prepare_trial(self.state,self.a,generate=self.generate([tool("replace_readme",{"text":over})]),acquire=self.acquire)
        self.assertEqual(list(self.state.iterdir()),[])

    def test_trial_model_response_history_step_and_time_remain_bounded(self):
        original="é"*8191+"x\n"
        with self.assertRaisesRegex(ModelError,"^model_limit$"):
            run_trial_model(self.a["task"],original,
                generate=lambda *_:tool("read_readme",sig="x"*(MAX_TRIAL_RESPONSE+1)),check=lambda *_:self.fail("check"))
        calls=[]
        def excessive_history(payload,remaining):
            calls.append(len(wire(payload,MAX_TRIAL_WIRE)))
            return tool("read_readme",sig="x"*60000)
        with self.assertRaisesRegex(ModelError,"^model_limit$"):
            run_trial_model(self.a["task"],original,generate=excessive_history,check=lambda *_:self.fail("check"))
        self.assertGreater(len(calls),1);self.assertLess(len(calls),MAX_STEPS)
        calls=[]
        def repeated_read(*_):
            calls.append(True);return tool("read_readme")
        with self.assertRaisesRegex(TrialError,"^step_limit$"):
            run_trial_model(self.a["task"],original,generate=repeated_read,check=lambda *_:self.fail("check"))
        self.assertEqual(len(calls),MAX_STEPS)
        clock=iter([0,0,0,61])
        with self.assertRaisesRegex(TrialError,"^timed_out$"):
            run_trial_model(self.a["task"],BASE,generate=repeated_read,check=lambda *_:self.fail("check"),clock=lambda:next(clock))

    def test_approval_and_fixed_public_fetch(self):
        for key,val in [("allowPublicFetch",False),("allowModelRead",False),("branch","dev"),
                        ("path","../secret"),("repo","evil/trial"),("baseSha","refs/heads/main")]:
            bad={**self.a,key:val}
            with self.assertRaisesRegex(TrialError,"not_approved"):
                prepare_trial(self.state,bad,generate=lambda *_:self.fail("model"),acquire=lambda *a,**k:self.fail("fetch"))
        with patch("trial.git") as run:
            fetch_public_approved(self.src,self.home,self.a)
            args=run.call_args.args
            self.assertIn("https://github.com/"+self.a["repo"]+".git",args)
            self.assertIn("--depth=1",args)
            self.assertIn("--no-recurse-submodules",args)
            self.assertTrue(run.call_args.kwargs["network"])
    def test_stale_and_model_refusals(self):
        wrong={**self.a,"baseSha":"a"*40}
        def fixture(repo,home,a,**kwargs):
            git(repo,home,"fetch","--depth=1","--",self.src.as_uri(),"refs/heads/main:refs/heads/source-main",fixture=True)
        with self.assertRaisesRegex(TrialError,"stale_base"):
            prepare_trial(self.state,wrong,generate=lambda *_:self.fail("model"),acquire=fixture)
        for calls in [[tool("finish")],[tool("exec",{"cmd":"cat ~/.ssh/id_rsa"})],
                      [tool("replace_readme",{"text":BASE}),tool("run_checks"),tool("finish")],
                      [tool("replace_readme",{"text":EDIT+"bad trailing spaces  \n"}),tool("run_checks"),tool("finish")]]:
            with self.assertRaises(TrialError):
                prepare_trial(self.state,self.a,generate=self.generate(calls),acquire=self.acquire)
        self.assertEqual(list(self.state.iterdir()),[])
    def test_no_credentials_hook_submodules_or_source_url(self):
        with patch.dict(os.environ,{"GITHUB_TOKEN":"fixture-secret","GIT_CONFIG_COUNT":"99","SSH_AUTH_SOCK":"/secret"}):
            env=git_env(self.home,network=True)
            self.assertEqual(env["GIT_ALLOW_PROTOCOL"],"https")
            self.assertEqual(env["GIT_CONFIG_GLOBAL"],"/dev/null")
            self.assertNotIn("GITHUB_TOKEN",env);self.assertNotIn("SSH_AUTH_SOCK",env);self.assertNotIn("GIT_CONFIG_COUNT",env)
            self.assertEqual(git_env(self.home)["GIT_ALLOW_PROTOCOL"],"")
        # Symlink README only: never read its destination or invoke model.
        (self.src/"README.md").unlink();(self.src/"README.md").symlink_to("private-placeholder.txt")
        git(self.src,self.home,"add","--","README.md");git(self.src,self.home,"commit","-m","Bad fixture")
        self.a["baseSha"]=sha(git(self.src,self.home,"rev-parse","HEAD"))
        with self.assertRaisesRegex(TrialError,"invalid_readme"):
            prepare_trial(self.state,self.a,generate=lambda *_:self.fail("model"),acquire=self.acquire)
        self.assertEqual(list(self.state.iterdir()),[])

if __name__=="__main__":unittest.main()
