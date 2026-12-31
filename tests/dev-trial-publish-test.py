import io
import json
import sys
import tempfile
import unittest
import uuid
from contextlib import redirect_stdout
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"common/dev-trial"))
from trial import git,sha,prepare_trial
from publish_trial import approved_publish,review_trial,main
BASE="# Trial fixture\n";EDIT=BASE+"Reviewed trial documentation.\n"
def tool(name,args={}):return {"candidates":[{"content":{"role":"model","parts":[{"functionCall":{"name":name,"args":args}}]}}]}
class PublishTrialTest(unittest.TestCase):
    def test_real_local_thin_bundle_verified_before_fake_remote_writer(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);home=root/"home";home.mkdir(mode=0o700);src=root/"src";src.mkdir(mode=0o700);state=root/"state";state.mkdir(mode=0o700)
            git(src,home,"init","--initial-branch=main","--template=")
            (src/"README.md").write_text(BASE)
            (src/"not-read.txt").write_text("SYNTHETIC")
            git(src,home,"add","--","README.md","not-read.txt");git(src,home,"commit","-m","fixture")
            base=sha(git(src,home,"rev-parse","HEAD"));job=str(uuid.uuid4())
            approval={"version":1,"repo":"freddiefujiwara/trial-fixture","branch":"main","baseSha":base,"jobId":job,"task":"Append reviewed trial documentation.","path":"README.md","allowPublicFetch":True,"allowModelRead":True}
            def acquire(repo,h,a,**_):
                git(repo,h,"fetch","--depth=1","--",src.as_uri(),"refs/heads/main:refs/heads/source-main",fixture=True)
            seq=iter([tool("read_readme"),tool("replace_readme",{"text":EDIT}),tool("run_checks"),tool("finish")])
            result=prepare_trial(state,approval,generate=lambda *_:next(seq),acquire=acquire)
            p=result["proposal"];calls=[]
            reviewed=review_trial(state,approval,result,acquire=acquire)
            self.assertEqual(reviewed["status"],"awaiting_operator_approval")
            self.assertIn("+Reviewed trial documentation.",reviewed["diff"])
            self.assertNotIn("not-read.txt",reviewed["diff"])
            self.assertIsNone(reviewed["prUrl"])
            class Remote:
                def __init__(self,repo,token,h):self.repo=repo;self.home=h;self.ref=None;self.assertion=(token=="FIXTURE_TOKEN")
                def remote_base(self):return base
                def branch_lookup(self,branch):return self.ref
                def push(self,checkout,branch,commit):
                    calls.append("push");assert self.assertion
                    assert git(checkout,self.home,"show",commit+":README.md").decode()==EDIT
                    assert git(checkout,self.home,"diff","--name-only",base,commit)==b"README.md\n"
                    self.ref=commit
                def open_or_find_pr(self,branch,commit,base_sha):
                    calls.append("pr");return "https://github.com/freddiefujiwara/trial-fixture/pull/1"
            with self.assertRaises(ValueError):
                approved_publish(state,approval,result,"wrong",token="FIXTURE_TOKEN",acquire=acquire,transport=Remote)
            self.assertEqual(calls,[])
            receipt=approved_publish(state,approval,result,p["digest"],token="FIXTURE_TOKEN",acquire=acquire,transport=Remote)
            self.assertEqual(calls,["push","pr"]);self.assertEqual(receipt["prUrl"],"https://github.com/freddiefujiwara/trial-fixture/pull/1")
            self.assertEqual(sha(git(src,home,"rev-parse","HEAD")),base)
            approval_file=root/"approval";approval_file.write_text(json.dumps(approval));approval_file.chmod(0o600)
            result_file=root/"proposal";result_file.write_text(json.dumps(result));result_file.chmod(0o600)
            args=["--approval",str(approval_file),"--proposal",str(result_file),"--state",str(state),"--approved-digest",p["digest"]]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(args,publish=lambda *_:self.fail("write")),0)
            # Existing login is opt-in and only passed into verified publication.
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(args+["--use-existing-gh-auth","--gh-path","/trusted/gh"],publish=lambda *_:self.fail("write")),0)
                self.assertNotIn("FIXTURETOKEN",output.getvalue())
            with patch("publish_trial.trusted_gh",return_value="/trusted/gh"),patch("publish_trial.existing_gh_token",return_value="FIXTURE_TOKEN") as auth:
                with self.assertRaises(ValueError):
                    approved_publish(state,approval,result,"wrong",use_existing_gh_auth=True,gh_path="/trusted/gh",acquire=acquire)
                auth.assert_not_called()
                class ExistingRemote(Remote):
                    def __init__(self,repo,token,h,*,gh):
                        assert gh=="/trusted/gh";super().__init__(repo,token,h)
                self.assertTrue(approved_publish(state,approval,result,p["digest"],use_existing_gh_auth=True,gh_path="/trusted/gh",acquire=acquire,transport=ExistingRemote)["ok"])
                auth.assert_called_once_with("/trusted/gh")
            artifact=state/(job+".bundle");artifact.write_bytes(artifact.read_bytes()+b"changed")
            calls.clear()
            with self.assertRaises(ValueError):
                approved_publish(state,approval,result,p["digest"],token="FIXTURE_TOKEN",acquire=acquire,transport=Remote)
            self.assertEqual(calls,[])
if __name__=="__main__":unittest.main()
