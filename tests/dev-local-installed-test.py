#!/usr/bin/env python3
"""Installed entrypoints, no network, live key, actual repo or service activation."""
import json
import os
import stat
import subprocess
import tempfile
import time
import uuid
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class InstalledLocalTest(unittest.TestCase):
    def test_private_bundle_and_commands_without_worker(self):
        with tempfile.TemporaryDirectory(prefix="fb-local-install-") as folder:
            root = Path(folder)
            home = root / "home"
            runtime = root / "run"
            home.mkdir(mode=0o700)
            runtime.mkdir(mode=0o700)
            env = {**os.environ, "HOME": str(home), "XDG_RUNTIME_DIR": str(runtime)}
            def run(*args, input=None):
                return subprocess.run(args, env=env, input=input, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, timeout=10)
            install = ["node", str(ROOT / "bin/faceboard-setup.mjs"), "dev-local"]
            self.assertEqual(run(*install).returncode, 0)
            self.assertEqual(list(home.iterdir()), [])
            first = run(*install, "--apply")
            if os.getuid() == 0:
                self.assertEqual(first.returncode, 2)
                return
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(run(*install, "--apply").returncode, 0)
            bin = home / ".local/bin"
            dest = home / ".local/share/faceboard-dev-local-v1"
            self.assertEqual(sorted(p.name for p in bin.iterdir()),
                             ["faceboard-dev-local-job", "faceboard-dev-local-worker"])
            self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o700)
            self.assertEqual({str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file()},{
                "dev-local/local_worker.py", "dev-local/faceboard-dev-local-job",
                "dev-jobs/worker.py", "dev-trial/trial.py", "dev-trial/run_trial.py",
                "dev-trial/publish_trial.py", "dev-model/model_loop.py",
                "dev-model/pr_contract.py", "dev-github/broker.py",
            })
            for entry in dest.rglob("*"):
                self.assertFalse(entry.is_symlink())
                self.assertEqual(entry.stat().st_uid, os.getuid())
                self.assertEqual(stat.S_IMODE(entry.stat().st_mode), 0o700 if entry.is_dir() else 0o600)
            # Real installed wrapper, Python isolated mode and installed imports.
            worker = run(str(bin / "faceboard-dev-local-worker"), "--help")
            self.assertEqual(worker.returncode, 0, worker.stderr)
            self.assertIn(b"--approval", worker.stdout)
            for command in ("review", "review-diff", "publish"):
                help_result = run(str(bin / "faceboard-dev-local-worker"), command, "--help")
                self.assertEqual(help_result.returncode, 0, help_result.stderr)
                self.assertIn(b"--approval", help_result.stdout)
            self.assertFalse((home / ".config").exists())
            unknown_job = str(uuid.uuid4())
            missing_state = root / "missing-state"
            missing_approval = root / "missing-approval.json"
            missing_credential = root / "missing-token-dir"
            common_args = ["--state", str(missing_state), "--approval", str(missing_approval)]
            for command, extra in (
                ("review-diff", []),
                ("publish", ["--approved-digest", "1"*64, "--credential-directory", str(missing_credential)]),
            ):
                refused = run(str(bin / "faceboard-dev-local-worker"), command, unknown_job, *common_args, *extra)
                self.assertNotEqual(refused.returncode, 0)
                self.assertFalse(json.loads(refused.stdout)["ok"])
            for path in (missing_state, missing_approval, missing_credential):
                self.assertFalse(path.exists())
            helper = run(str(bin / "faceboard-dev-local-job"), "discover")
            self.assertNotEqual(helper.returncode, 0)
            self.assertEqual(json.loads(helper.stdout), {"ok":False,"code":"unavailable"})
            self.assertEqual(list(runtime.iterdir()), [])
            self.assertFalse((home / ".config").exists())
            # Changed command does not get overwritten.
            command = bin / "faceboard-dev-local-worker"
            command.write_text("# changed by operator\n")
            self.assertEqual(run(*install, "--apply").returncode, 2)
            self.assertEqual(command.read_text(), "# changed by operator\n")

    def test_installed_separate_socket_discover_and_reject_unapproved(self):
        if os.getuid() == 0:
            self.skipTest("unprivileged install required")
        with tempfile.TemporaryDirectory(prefix="fb-local-socket-") as folder:
            root = Path(folder)
            home = root / "home"; home.mkdir(mode=0o700)
            runtime = root / "run"; runtime.mkdir(mode=0o700)
            state = root / "state"
            model = root / "model"; model.mkdir(mode=0o700)
            approval = root / "approval.json"
            approval.write_text(json.dumps({
                "version":1,"mode":"local-readme","repoAlias":"trial",
                "repo":"freddiefujiwara/trial-fixture","branch":"main","baseSha":"1"*40,
                "task":"Exact approved README task.","path":"README.md",
                "allowPublicFetch":True,"allowModelRead":True,"allowModelCost":True,
            })); approval.chmod(0o600)
            (model/"model.json").write_text('{"version":1,"model":"gemini-fixture-test"}')
            (model/"api-key").write_text("FIXTURE_NOT_A_REAL_KEY")
            for p in model.iterdir(): p.chmod(0o600)
            env = {**os.environ, "HOME":str(home), "XDG_RUNTIME_DIR":str(runtime)}
            def run(*args, input=None):
                return subprocess.run(args, env=env, input=input, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, timeout=10)
            install = ["node",str(ROOT/"bin/faceboard-setup.mjs")]
            for mode in ("dev-jobs","dev-local"):
                result=run(*install,mode,"--apply")
                self.assertEqual(result.returncode,0,result.stderr)
            bin=home/".local/bin"
            worker=bin/"faceboard-dev-local-worker"
            sock=runtime/"faceboard-dev-local-jobs.sock"
            process=subprocess.Popen([str(worker),"--approval",str(approval),"--state",str(state),
                                      "--model-directory",str(model)],env=env,stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE)
            try:
                for _ in range(100):
                    if sock.exists() or process.poll() is not None: break
                    time.sleep(.02)
                if not sock.exists():
                    process.terminate()
                    stdout,stderr=process.communicate(timeout=5)
                    self.fail("installed local worker failed to start: "+stderr.decode(errors="replace"))
                self.assertEqual(stat.S_IMODE(sock.stat().st_mode),0o600)
                self.assertFalse((runtime/"faceboard-dev-jobs.sock").exists())
                helper=bin/"faceboard-dev-local-job"
                discovery=run(str(helper),"discover")
                self.assertEqual(discovery.returncode,0,discovery.stderr)
                self.assertEqual(json.loads(discovery.stdout),{"ok":True,"devJobs":True,"mode":"local-readme"})
                old=run(str(bin/"faceboard-dev-job"),"discover")
                self.assertNotEqual(old.returncode,0)
                self.assertEqual(json.loads(old.stdout),{"ok":False,"code":"unavailable"})
                # Never send the approved task: no GitHub or Gemini request even in test.
                rejected=run(str(helper),"submit",input=json.dumps({
                    "repoAlias":"trial","task":"Unapproved fixture task.","requestId":str(uuid.uuid4())
                }).encode())
                self.assertEqual(json.loads(rejected.stdout),{"ok":False,"code":"not_approved"})
                fake_job=str(uuid.uuid4())
                missing=run(str(helper),"status",fake_job)
                self.assertEqual(json.loads(missing.stdout),{"ok":False,"code":"not_found"})
                review=run(str(worker),"review",fake_job,"--state",str(state),"--approval",str(approval))
                self.assertNotEqual(review.returncode,0)
                self.assertEqual(json.loads(review.stdout),{"ok":False,"code":"unavailable"})
                review_diff=run(str(worker),"review-diff",fake_job,"--state",str(state),"--approval",str(approval))
                self.assertNotEqual(review_diff.returncode,0)
                self.assertFalse(json.loads(review_diff.stdout)["ok"])
                publication=run(str(worker),"publish",fake_job,"--state",str(state),"--approval",str(approval),
                                "--approved-digest","1"*64,"--credential-directory",str(root/"no-token"))
                self.assertNotEqual(publication.returncode,0)
                self.assertFalse(json.loads(publication.stdout)["ok"])
                self.assertFalse((root/"no-token").exists())
                receipts=state/"publications"
                self.assertFalse(receipts.exists() and list(receipts.iterdir()))
                self.assertEqual(list((state/"local-artifacts").iterdir()),[])
                self.assertEqual(list(state.glob("*.json")),[])
                self.assertFalse((home/".config").exists())
            finally:
                if process.poll() is None:process.terminate()
                try:stdout,stderr=process.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill();stdout,stderr=process.communicate(timeout=5)
                self.assertNotIn(b"FIXTURE_NOT_A_REAL_KEY",stdout+stderr)


if __name__ == "__main__":
    unittest.main()
