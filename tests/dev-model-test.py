import importlib.util
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"common/dev-model"))
from model_loop import run_fixture, GeminiTransport, GeminiTrialTransport, ModelError, TASK, BASE, EXPECTED, MAX_WIRE, MAX_TRIAL_WIRE, MAX_TRIAL_RESPONSE, wire
from pr_contract import proposal,validate

def tool(name,args={},signature="fixture-opaque"):
    return {"candidates":[{"content":{"role":"model","parts":[{"functionCall":{"name":name,"args":args},"thoughtSignature":signature}]}}]}

class ModelTest(unittest.TestCase):
    def test_actual_loop_file_and_signature(self):
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/"README.md";target.write_text(BASE)
            seen=[]
            responses=iter([tool("read_readme"),tool("replace_readme",{"text":EXPECTED}),tool("run_checks"),tool("finish")])
            def generate(payload,remaining):
                seen.append(json.loads(json.dumps(payload)))
                return next(responses)
            result=run_fixture(TASK,generate=generate,read=target.read_text,replace=target.write_text,check=lambda:target.read_text()==EXPECTED)
            self.assertEqual(result["status"],"succeeded");self.assertEqual(target.read_text(),EXPECTED)
            self.assertEqual(seen[1]["contents"][1]["parts"][0]["thoughtSignature"],"fixture-opaque")
            self.assertEqual(seen[1]["contents"][2]["parts"][0]["functionResponse"]["response"]["text"],BASE)
            self.assertIsNone(result["prUrl"])
    def test_fail_closed(self):
        for name,args in [("shell",{"command":"echo"}),("replace_readme",{"text":"bad"}),("finish",{}),("read_readme",{"path":"/home/user"})]:
            with self.assertRaises(ModelError):
                run_fixture(TASK,generate=lambda *_:tool(name,args),read=lambda:BASE,replace=Mock(),check=lambda:True)
        with self.assertRaises(ModelError):
            run_fixture("other",generate=Mock(),read=Mock(),replace=Mock(),check=Mock())
        with self.assertRaises(ModelError):
            run_fixture(TASK,generate=lambda *_:tool("read_readme"),read=lambda:BASE,replace=Mock(),check=Mock())
        with self.assertRaises(ModelError):
            run_fixture(TASK,generate=Mock(),read=Mock(),replace=Mock(),check=Mock(),cancel=lambda:True)
    def test_official_transport_shape_no_real_network(self):
        response=Mock()
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        response.geturl.return_value="https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
        response.read.return_value=json.dumps(tool("read_readme")).encode()
        opener=Mock();opener.open.return_value=response
        transport=GeminiTransport("gemini-2.5-flash","FIXTUREKEY0000000000",opener=opener)
        self.assertEqual(transport({"contents":[]},4),tool("read_readme"))
        req=opener.open.call_args.args[0]
        self.assertEqual(req.full_url,response.geturl.return_value)
        self.assertEqual(req.get_method(),"POST")
        self.assertIn("FIXTUREKEY",req.get_header("X-goog-api-key"))
        self.assertNotIn(b"FIXTUREKEY",req.data)
        opener.open.side_effect=RuntimeError("FIXTUREKEY")
        with self.assertRaisesRegex(ModelError,"^model_unavailable$"):
            transport({},4)
        with self.assertRaises(ModelError):
            GeminiTransport("https://example.invalid","FIXTUREKEY0000000000")
    def test_trial_only_transport_request_and_response_caps(self):
        response=Mock()
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        response.geturl.return_value="https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
        response.read.return_value=json.dumps(tool("read_readme")).encode()
        opener=Mock();opener.open.return_value=response
        fixture=GeminiTransport("gemini-2.5-flash","FIXTUREKEY0000000000",opener=opener)
        trial=GeminiTrialTransport("gemini-2.5-flash","FIXTUREKEY0000000000",opener=opener)
        larger={"contents":[{"text":"é"*20000}]}
        self.assertGreater(len(wire(larger,MAX_TRIAL_WIRE)),MAX_WIRE)
        with self.assertRaisesRegex(ModelError,"^model_limit$"):fixture(larger,4)
        opener.open.assert_not_called()
        self.assertEqual(trial(larger,4),tool("read_readme"))
        self.assertEqual(opener.open.call_args.args[0].data,wire(larger,MAX_TRIAL_WIRE))
        response.read.assert_called_once_with(MAX_TRIAL_RESPONSE+1)
        self.assertEqual(MAX_TRIAL_RESPONSE,MAX_WIRE)
        opener.reset_mock()
        with self.assertRaisesRegex(ModelError,"^model_limit$"):
            trial({"contents":"x"*(MAX_TRIAL_WIRE+1)},4)
        opener.open.assert_not_called()
        response.read.return_value=b"x"*(MAX_TRIAL_RESPONSE+1)
        with self.assertRaisesRegex(ModelError,"^model_limit$"):
            trial({"contents":[]},4)
        for status,code in [(401,"model_auth_denied"),(403,"model_auth_denied"),(429,"model_rate_limited"),(400,"model_request_rejected"),(503,"model_service_error"),(404,"model_http_error")]:
            opener.open.side_effect=urllib.error.HTTPError("https://example.invalid/SECRET_SENTINEL",status,"SECRET_SENTINEL",{},None)
            with self.assertRaisesRegex(ModelError,"^"+code+"$"):
                trial({},4)
        opener.open.side_effect=RuntimeError("SECRET_SENTINEL")
        with self.assertRaisesRegex(ModelError,"^model_unavailable$"):
            trial({},4)

    def test_pr_contract_requires_exact_reviewed_digest_and_git_state(self):
        data={"repo":"freddiefujiwara/fixture","job_id":"12345678-1234-4123-8123-123456789abc","base_sha":"a"*40,"commit_sha":"b"*40,"changed_paths":["README.md"],"tests_passed":True}
        p=proposal(**data)
        kwargs=dict(registered_repo=data["repo"],actual_base=data["base_sha"],actual_commit=data["commit_sha"],actual_paths=["README.md"],actual_tests=True)
        self.assertEqual(validate(p,p["digest"],**kwargs),{"ok":True,"status":"ready_for_authorized_broker","prUrl":None})
        for modified in [{**p,"base":"other"},{**p,"head":"main"},{**p,"operation":"merge"},{**p,"repository":"freddiefujiwara/other"}]:
            with self.assertRaises(ValueError):validate(modified,p["digest"],**kwargs)
        with self.assertRaises(ValueError):validate(p,"bad",**kwargs)
        with self.assertRaises(ValueError):validate(p,p["digest"],**{**kwargs,"actual_commit":"c"*40})
        with self.assertRaises(ValueError):proposal(**{**data,"tests_passed":False})
        with self.assertRaises(ValueError):proposal(**{**data,"changed_paths":[".github/workflows/publish.yml"]})
if __name__=="__main__":unittest.main()
