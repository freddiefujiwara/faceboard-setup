import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"common/dev-github"))
sys.path.insert(0,str(ROOT/"common/dev-model"))
from broker import GitHubTransport,publish_verified,BrokerError,run_fixed,trusted_gh,existing_gh_token
from pr_contract import proposal,validate
REPO="freddiefujiwara/fixture";JOB="12345678-1234-4123-8123-123456789abc";BRANCH="faceboard-job-"+JOB;BASE="a"*40;COMMIT="b"*40
PR={"state":"open","head":{"ref":BRANCH,"sha":COMMIT,"repo":{"full_name":REPO}},"base":{"ref":"main","sha":BASE,"repo":{"full_name":REPO}},"html_url":"https://github.com/"+REPO+"/pull/1"}
P=proposal(repo=REPO,job_id=JOB,base_sha=BASE,commit_sha=COMMIT,changed_paths=["README.md"],tests_passed=True)
def inspect(_):
    return {"base":BASE,"commit":COMMIT,"paths":["README.md"],"tests":True}
class BrokerTest(unittest.TestCase):
    def test_actual_subprocess_output_bound(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(run_fixed([sys.executable,"-c","print('fixture')"],{"PATH":"/usr/bin:/bin"},folder),b"fixture\n")
            with self.assertRaisesRegex(BrokerError,"operation_failed"):
                run_fixed([sys.executable,"-c","print('x'*40000)"],{"PATH":"/usr/bin:/bin"},folder)

    def test_explicit_gh_and_existing_auth_without_environment_token(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);gh=root/"gh"
            gh.write_text("#!/bin/sh\n[ \"$*\" = 'auth token --hostname github.com --user freddiefujiwara --no-refresh' ] || exit 1\n[ -z \"$GH_TOKEN\" ] || exit 2\nprintf '%s\\n' FIXTURETOKEN0000000\n")
            gh.chmod(0o700)
            self.assertEqual(trusted_gh(gh),str(gh))
            from unittest.mock import patch
            with patch.dict(os.environ,{"GH_TOKEN":"DO_NOT_INHERIT"}):
                self.assertEqual(existing_gh_token(str(gh)),"FIXTURETOKEN0000000")
            calls=[]
            def execute(argv,env,cwd):
                calls.append(argv);self.assertEqual(env["GH_TOKEN"],"FIXTURETOKEN0000000")
                return json.dumps({"ref":"refs/heads/main","object":{"sha":BASE}}).encode()
            transport=GitHubTransport(REPO,"FIXTURETOKEN0000000",root,execute=execute,gh=str(gh))
            self.assertEqual(transport.remote_base(),BASE);self.assertEqual(calls[0][0],str(gh))
            self.assertNotIn("FIXTURETOKEN",str(calls))
            for invalid in ("gh",root/"missing"/"gh",root/".."/root.name/"gh"):
                with self.assertRaises(BrokerError):trusted_gh(invalid)
            gh.chmod(0o777)
            with self.assertRaises(BrokerError):trusted_gh(gh)
            gh.chmod(0o600)
            with self.assertRaises(BrokerError):trusted_gh(gh)
            gh.unlink();gh.symlink_to("/usr/bin/git")
            with self.assertRaises(BrokerError):trusted_gh(gh)
            with self.assertRaises(BrokerError):existing_gh_token(str(gh),execute=lambda *_:b"invalid")
    def test_fixed_argv_and_idempotent_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            calls=[];state={"branch":False,"pr":False}
            def execute(argv,env,cwd):
                calls.append(argv)
                self.assertNotIn("FIXTURETOKEN",str(argv))
                if argv[0].endswith("git"):
                    self.assertIn("--force-with-lease=refs/heads/"+BRANCH+":",argv)
                    self.assertEqual(argv[-1],COMMIT+":refs/heads/"+BRANCH)
                    self.assertNotIn("GH_TOKEN",env)
                    self.assertIn("FACEBOARD_BROKER_TOKEN",env)
                    state["branch"]=True;return b""
                self.assertIn("GH_TOKEN",env)
                path=argv[6];method=argv[5]
                if path.endswith("/ref/heads/main"):value={"ref":"refs/heads/main","object":{"sha":BASE}}
                elif "/matching-refs/" in path:value=[{"ref":"refs/heads/"+BRANCH,"object":{"sha":COMMIT}}] if state["branch"] else []
                elif path.endswith("/pulls") and method=="GET":value=[PR] if state["pr"] else []
                elif path.endswith("/pulls") and method=="POST":state["pr"]=True;value=PR
                else:self.fail(argv)
                return json.dumps(value).encode()
            transport=GitHubTransport(REPO,"FIXTURETOKEN0000000",Path(folder),execute=execute)
            kwargs=dict(proposed=P,approved_digest=P["digest"],registered_repo=REPO,inspect=inspect,validate=validate,transport=transport,checkout=Path(folder))
            with self.assertRaises(ValueError):publish_verified(**{**kwargs,"approved_digest":"wrong"})
            self.assertEqual(calls,[])
            self.assertEqual(publish_verified(**kwargs),{"ok":True,"prUrl":PR["html_url"]})
            self.assertEqual(publish_verified(**kwargs),{"ok":True,"prUrl":PR["html_url"]})
            self.assertEqual(sum(x[0].endswith("git") for x in calls),1)
            self.assertEqual(sum(x[0].endswith("gh") and x[5]=="POST" for x in calls),1)
    def test_branch_conflict_stale_base_no_write(self):
        class Transport:
            repo=REPO
            def remote_base(self):return BASE
            def branch_lookup(self,_):return "c"*40
            def push(self,*args):raise AssertionError("unexpected write")
        t=Transport()
        kwargs=dict(proposed=P,approved_digest=P["digest"],registered_repo=REPO,inspect=inspect,validate=validate,transport=t,checkout="fixture")
        with self.assertRaisesRegex(BrokerError,"branch_conflict"):publish_verified(**kwargs)
        t.remote_base=lambda:"c"*40
        with self.assertRaisesRegex(BrokerError,"stale_base"):publish_verified(**kwargs)
if __name__=="__main__":unittest.main()
