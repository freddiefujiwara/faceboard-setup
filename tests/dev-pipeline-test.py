import sys
import tempfile
import unittest
import uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"common/dev-pipeline"))
from pipeline import build_fixture,fixture_publish,TASK,EXPECTED

def tool(name,args={}):
    return {"candidates":[{"content":{"role":"model","parts":[{"functionCall":{"name":name,"args":args},"thoughtSignature":"fixture-signature"}]}}]}

class PipelineTest(unittest.TestCase):
    def test_full_fixture_and_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);job=str(uuid.uuid4())
            responses=iter([tool("read_readme"),tool("replace_readme",{"text":EXPECTED}),tool("run_checks"),tool("finish")])
            result=build_fixture(root,task=TASK,job_id=job,generate=lambda *_:next(responses))
            self.assertEqual(result["status"],"awaiting_fixture_approval")
            self.assertEqual((root/(job+".bundle")).stat().st_mode&0o777,0o600)
            p=result["proposal"]
            with self.assertRaises(ValueError):fixture_publish(root,proposed=p,approved_digest="wrong")
            with self.assertRaises(ValueError):fixture_publish(root,proposed={**p,"head":"main"},approved_digest=p["digest"])
            self.assertEqual(fixture_publish(root,proposed=p,approved_digest=p["digest"]),{"ok":True,"status":"fixture_branch_pushed_verified","prUrl":None})
if __name__=="__main__":unittest.main()
