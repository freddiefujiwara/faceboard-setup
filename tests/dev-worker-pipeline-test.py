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
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "common/dev-jobs"))
import worker
import pipeline_fixture

APPROVAL = {"version":1, "repoAlias":"fixture", "task":worker.FIXTURE_TASK, "mode":"fixture"}


def request(request_id=None):
    return {"version":1,"operation":"submit_dev_job","repoAlias":"fixture","task":worker.FIXTURE_TASK,"requestId":request_id or str(uuid.uuid4())}


def status(job, action="job_status"):
    return {"version":1,"operation":action,"jobId":job}


def wait_terminal(jobs, job):
    for _ in range(300):
        value = jobs.dispatch(status(job))["job"]
        if value["status"] in worker.TERMINAL:
            return value
        time.sleep(.01)
    raise AssertionError("job did not finish")


class WorkerPipelineTest(unittest.TestCase):
    def test_cancel_cleanup_and_state_modes(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / "state"
            # Deterministically exercise cancellation after an artifact was
            # staged, independent of the sandbox's speed on a given CI host.
            ready = threading.Event()
            def fake_run(state, *, task, job, cancel, deadline):
                artifact = state / "artifacts" / job
                artifact.mkdir(mode=0o700)
                (artifact / "partial").write_text("synthetic")
                ready.set()
                if not cancel.wait(2):
                    raise AssertionError("cancel not received")
                raise InterruptedError
            with patch.object(pipeline_fixture,"run",fake_run):
                jobs = worker.Jobs(state, APPROVAL, pipeline=True)
                initial = request()
                first = jobs.dispatch(initial)["job"]
                job = first["jobId"]
                self.assertTrue(ready.wait(2))
                self.assertEqual(jobs.dispatch(request())["code"],"busy")
                jobs.dispatch(status(job,"cancel_job"))
                self.assertEqual(wait_terminal(jobs,job)["status"],"cancelled")
                self.assertFalse((state/"artifacts"/job).exists())
                self.assertEqual(jobs.dispatch(initial)["job"]["jobId"],job)
            jobs = worker.Jobs(state,APPROVAL,pipeline=True)
            self.assertEqual(jobs.dispatch(initial)["job"]["status"],"cancelled")
            with self.assertRaises(ValueError):
                worker.Jobs(state,APPROVAL)
            baseline = Path(folder)/"baseline"
            old = worker.Jobs(baseline,APPROVAL)
            oldjob = old.dispatch(request())["job"]["jobId"]
            wait_terminal(old,oldjob)
            with self.assertRaises(ValueError):
                worker.Jobs(baseline,APPROVAL,pipeline=True)
            # Recovery of orphaned known partial artifact/staging.
            orphan = state/"artifacts"/job
            orphan.mkdir(mode=0o700)
            (orphan/"partial").write_text("synthetic")
            stage = state/"artifacts"/".stage-crash"
            stage.mkdir(mode=0o700)
            worker.Jobs(state,APPROVAL,pipeline=True)
            self.assertFalse(orphan.exists())
            self.assertFalse(stage.exists())

    def test_actual_git_durable_artifact_with_synthetic_sandbox(self):
        # This test exercises real model loop, Git clone/worktree/commit/bundle
        # and durable proposal/check/review without claiming a bwrap run.
        import pipeline
        import runner
        def fixture_executor(command, task, **kwargs):
            tree = Path(command[command.index("--bind")+1])
            self.assertEqual(task,worker.FIXTURE_TASK)
            (tree/"README.md").write_bytes(runner.EXPECTED_README)
        def git_fixture(state, **kwargs):
            return runner.run_fixture(state, execute=fixture_executor, **kwargs)
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)/"state"
            jobs = worker.Jobs(state,APPROVAL,pipeline=True)
            initial = request()
            with patch.object(pipeline,"git_fixture",git_fixture):
                job = jobs.dispatch(initial)["job"]["jobId"]
                self.assertEqual(wait_terminal(jobs,job)["status"],"succeeded")
            artifact = state/"artifacts"/job
            proposal_file = artifact/"proposal.json"
            before = proposal_file.read_bytes()
            result = pipeline_fixture.review(state,job,jobs.jobs[job])
            self.assertTrue(result["ok"])
            self.assertEqual(result["proposal"],json.loads(before))
            self.assertEqual(proposal_file.read_bytes(),before)
            self.assertEqual(worker.Jobs(state,APPROVAL,pipeline=True).dispatch(initial)["job"]["jobId"],job)
            proposal_file.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                pipeline_fixture.review(state,job,jobs.jobs[job])

    def test_actual_installed_pipeline_worker_and_client(self):
        with tempfile.TemporaryDirectory(prefix="fb-pipeline-worker-") as folder:
            root = Path(folder)
            home = root/"home"; home.mkdir(mode=0o700)
            runtime = root/"run"; runtime.mkdir(mode=0o700)
            state = root/"state"
            approval = root/"approval"
            approval.write_text(json.dumps(APPROVAL)); approval.chmod(0o600)
            env = {**os.environ,"HOME":str(home),"XDG_RUNTIME_DIR":str(runtime),"PYTHONDONTWRITEBYTECODE":"1"}
            install = ["node", str(ROOT/"bin/faceboard-setup.mjs"), "dev-pipeline", "--apply"]
            subprocess.run(install,env=env,check=True,stdout=subprocess.DEVNULL,timeout=10)
            subprocess.run(install,env=env,check=True,stdout=subprocess.DEVNULL,timeout=10)
            bin = home/".local/bin"
            executable = bin/"faceboard-dev-pipeline-worker"
            client = bin/"faceboard-dev-job"
            self.assertFalse((bin/"faceboard-dev-job-worker").exists())
            self.assertFalse((home/".config").exists())
            sock = runtime/"faceboard-dev-jobs.sock"
            command = [str(executable),"--socket",str(sock),"--state",str(state),"--approval",str(approval)]

            def start():
                proc = subprocess.Popen(command,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                for _ in range(100):
                    if sock.exists() or proc.poll() is not None: break
                    time.sleep(.02)
                if not sock.exists():
                    proc.terminate();proc.wait(5);proc.stderr.close()
                    raise AssertionError("pipeline worker socket startup failed")
                return proc

            def stop(proc):
                if proc.poll() is None:
                    proc.terminate();proc.wait(5)
                proc.stderr.close()

            def call(*args, data=None, expected=0):
                result = subprocess.run([str(client),*args],env=env,input=None if data is None else json.dumps(data).encode(),
                                        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=6)
                self.assertEqual(result.returncode,expected)
                return json.loads(result.stdout)

            def review(job, expected=0):
                result = subprocess.run([str(executable),"review",job,"--state",str(state)],env=env,
                                        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
                self.assertEqual(result.returncode,expected)
                return json.loads(result.stdout)

            def terminal(job):
                end = time.monotonic()+35
                while time.monotonic()<end:
                    result = call("status",job)
                    if result["status"] in worker.TERMINAL:
                        return result
                    time.sleep(.05)
                raise AssertionError("pipeline job did not finish")

            proc = start()
            try:
                self.assertEqual(call("discover"),{"ok":True,"devJobs":True,"mode":"fixture"})
                input_data = {k:v for k,v in request().items() if k in {"repoAlias","task","requestId"}}
                self.assertEqual(call("submit",data={**input_data,"task":"unapproved"})["code"],"not_approved")
                self.assertEqual(call("status",str(uuid.uuid4()))["code"],"not_found")
                self.assertFalse(review(str(uuid.uuid4()),expected=1)["ok"])
                first = call("submit",data=input_data)
                job = first["jobId"]
                self.assertEqual(call("submit",data=input_data)["jobId"],job)
                finished = terminal(job)
                self.assertEqual(finished,{"ok":True,"jobId":job,"status":"succeeded",
                                          "summary":"Fixture README changed and verified; no GitHub request.","prUrl":None})
                artifact = state/"artifacts"/job
                bundle = artifact/(job+".bundle")
                proposal_file = artifact/"proposal.json"
                self.assertEqual(bundle.stat().st_mode&0o777,0o600)
                self.assertEqual(proposal_file.stat().st_mode&0o777,0o600)
                self.assertEqual(artifact.stat().st_mode&0o777,0o700)
                digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
                view = review(job)
                self.assertTrue(view["ok"])
                self.assertEqual(view["proposal"],json.loads(proposal_file.read_text()))
                self.assertEqual(view["proposal"]["jobId"],job)
                self.assertEqual(view["proposal"]["head"],"faceboard-job-"+job)
                self.assertIsNone(view["prUrl"])
                self.assertEqual(hashlib.sha256(bundle.read_bytes()).hexdigest(),digest)
                # Operator-only review cannot be invoked through the voice/client.
                self.assertFalse(call("review",job,expected=1)["ok"])
                self.assertEqual(call("submit",data=input_data)["jobId"],job)
                self.assertEqual(list((state/"artifacts").iterdir()),[artifact])
                # A second real job cancelled while running; do not retain its
                # bundle/proposal. Local commands are serialized by worker.
                another = call("submit",data={**input_data,"requestId":str(uuid.uuid4())})["jobId"]
                call("cancel",another)
                self.assertEqual(terminal(another)["status"],"cancelled")
                self.assertFalse((state/"artifacts"/another).exists())
                self.assertFalse(review(another,expected=1)["ok"])
            finally:
                stop(proc)
            # State and verified artifact survive restart; no duplicate execution.
            proc = start()
            try:
                self.assertEqual(call("submit",data=input_data)["jobId"],job)
                self.assertEqual(call("status",job)["status"],"succeeded")
                self.assertEqual(review(job)["proposal"],view["proposal"])
                self.assertEqual(hashlib.sha256(bundle.read_bytes()).hexdigest(),digest)
                proposal_file.write_bytes(b"{}")
                self.assertFalse(review(job,expected=1)["ok"])
            finally:
                stop(proc)


if __name__ == "__main__":
    unittest.main()
