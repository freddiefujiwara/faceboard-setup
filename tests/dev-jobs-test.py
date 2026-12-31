#!/usr/bin/env python3
import importlib.util
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "common/dev-jobs"
sys.path.insert(0, str(MODULE))
import worker

APPROVAL = {"version":1, "repoAlias":"fixture", "task":worker.FIXTURE_TASK, "mode":"fixture"}


def submit(request_id=None, **kwargs):
    return dict({"version":1,"operation":"submit_dev_job","repoAlias":"fixture","task":worker.FIXTURE_TASK,
                 "requestId":request_id or str(uuid.uuid4())}, **kwargs)


def status(job_id, op="job_status"):
    return {"version":1, "operation":op, "jobId":job_id}


def wait_terminal(jobs, job_id):
    for _ in range(100):
        job = jobs.dispatch(status(job_id))["job"]
        if job["status"] in worker.TERMINAL:
            return job
        time.sleep(.01)
    raise AssertionError("job did not finish")


class WorkerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state = self.root / "state"
        self.approval = self.root / "approval.json"
        self.approval.write_text(json.dumps(APPROVAL))
        self.approval.chmod(0o600)

    def tearDown(self):
        self.temp.cleanup()

    def test_approval_refused_and_fixture_idempotent(self):
        self.assertEqual(worker.load_approval(self.approval), APPROVAL)
        self.approval.chmod(0o644)
        with self.assertRaises(ValueError):
            worker.load_approval(self.approval)
        self.approval.chmod(0o600)
        jobs = worker.Jobs(self.state, APPROVAL)
        self.assertEqual(jobs.dispatch(submit(repoAlias="other"))["code"], "not_approved")
        self.assertEqual(jobs.dispatch(submit(task="rm -rf /"))["code"], "not_approved")
        self.assertEqual(jobs.dispatch(submit(command="echo"))["code"], "unsupported")
        self.assertEqual(jobs.dispatch({"version":True,"operation":"discover"})["code"], "invalid")
        initial = submit()
        result = jobs.dispatch(initial)["job"]
        job_id = result["jobId"]
        self.assertEqual(jobs.dispatch(initial)["job"]["jobId"], job_id)
        finished = wait_terminal(jobs, job_id)
        self.assertEqual(finished["status"], "succeeded")
        self.assertIsNone(finished["prUrl"])
        self.assertEqual(list(self.state.glob("fixture-*")), [])
        reloaded = worker.Jobs(self.state, APPROVAL)
        self.assertEqual(reloaded.dispatch(initial)["job"]["jobId"], job_id)
        self.assertEqual(reloaded.dispatch(status(str(uuid.uuid4())))["code"], "not_found")

    def test_busy_cancel_timeout_restart(self):
        ready = threading.Event()
        def slow(folder, cancel, deadline):
            ready.set()
            while not cancel.wait(.005):
                if time.monotonic() >= deadline:
                    raise TimeoutError
            raise InterruptedError
        jobs = worker.Jobs(self.state, APPROVAL, timeout=.2, run=slow)
        first = jobs.dispatch(submit())["job"]["jobId"]
        self.assertTrue(ready.wait(1))
        self.assertEqual(jobs.dispatch(submit())["code"], "busy")
        jobs.dispatch(status(first, "cancel_job"))
        self.assertEqual(wait_terminal(jobs, first)["status"], "cancelled")
        second = jobs.dispatch(submit())["job"]["jobId"]
        self.assertEqual(wait_terminal(jobs, second)["status"], "timed_out")
        # Synthetic orphan: startup marks it interrupted, never retries.
        p = self.state / (second + ".json")
        data = json.loads(p.read_text())
        data["status"] = "running"
        p.write_text(json.dumps(data))
        self.assertEqual(worker.Jobs(self.state, APPROVAL).dispatch(status(second))["job"]["status"], "interrupted")

    def test_entrypoint(self):
        env = {**os.environ, "XDG_RUNTIME_DIR":str(self.root), "PYTHONDONTWRITEBYTECODE":"1"}
        sock = self.root / "faceboard-dev-jobs.sock"
        process = subprocess.Popen([sys.executable, str(MODULE / "worker.py"), "--socket", str(sock), "--state", str(self.state),
                                    "--approval", str(self.approval)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            for _ in range(100):
                if sock.exists() or process.poll() is not None:
                    break
                time.sleep(.02)
            self.assertTrue(sock.exists(), "worker socket startup failed")
            self.assertEqual(stat.S_IMODE(sock.lstat().st_mode), 0o600)
            def client(*args, data=None):
                result = subprocess.run([sys.executable, str(MODULE / "faceboard-dev-job"), *args], env=env,
                                        input=None if data is None else json.dumps(data).encode(),
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=6)
                self.assertEqual(result.returncode, 0)
                return json.loads(result.stdout)
            self.assertEqual(client("discover"), {"ok":True,"devJobs":True,"mode":"fixture"})
            req = {k:v for k,v in submit().items() if k in {"repoAlias","task","requestId"}}
            first = client("submit", data=req)
            self.assertTrue(first["ok"])
            job_id = first["jobId"]
            self.assertEqual(client("submit", data=req)["jobId"], job_id)
            for _ in range(50):
                result = client("status", job_id)
                if result["status"] in worker.TERMINAL:
                    break
                time.sleep(.01)
            self.assertEqual(result["status"], "succeeded")
            self.assertIsNone(result["prUrl"])
            self.assertEqual(client("cancel", job_id)["status"], "succeeded")
            self.assertEqual(client("submit", data={**req,"task":"other"})["code"], "not_approved")
            # Dedicated cross-repository CI pins the exact Gemini fixture module.
            module = os.environ.get("GEMINI_FIXTURE_MODULE")
            if module:
                home = self.root / "home"
                bin_path = home / ".local/bin"
                bin_path.mkdir(parents=True)
                exe = bin_path / "faceboard-dev-job"
                exe.write_bytes((MODULE / "faceboard-dev-job").read_bytes())
                exe.chmod(0o755)
                code = """const {devJobClient,permitDevJob}=await import(process.argv[1]);
const task=process.argv[2],args={repoAlias:'fixture',task};
if(!permitDevJob('submit_dev_job',args,'fixture start '+task))process.exit(1);
const client=devJobClient();if(!await client.discover())process.exit(2);
const job=await client.run('submit_dev_job',args);
let status=job;
for(let i=0;i<50&&status.status!=='succeeded';i++){await new Promise(r=>setTimeout(r,20));status=await client.run('job_status',{jobId:job.jobId});}
if(status.status!=='succeeded'||status.prUrl!==null)process.exit(3);
const same=await client.run('submit_dev_job',args);if(same.jobId!==job.jobId)process.exit(4);
const cancelled=await client.run('cancel_job',{jobId:job.jobId});if(cancelled.status!=='succeeded')process.exit(5);
console.log('GEMINI_FIXTURE_REAL_ENTRY_OK');"""
                cross = subprocess.run(["node","--input-type=module","-e",code,Path(module).resolve().as_uri(),worker.FIXTURE_TASK],
                                       env={**env,"HOME":str(home)},stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)
                self.assertEqual(cross.returncode,0,cross.stderr.decode())
                self.assertIn(b"GEMINI_FIXTURE_REAL_ENTRY_OK",cross.stdout)

        finally:
            process.terminate()
            process.wait(5)
            process.stderr.close()


if __name__ == "__main__":
    unittest.main()
