#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "common/dev-runner"
sys.path.insert(0, str(BASE))
import runner


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name)
        self.job = str(uuid.uuid4())

    def tearDown(self):
        self.temp.cleanup()

    def test_broker_real_git_fixture(self):
        # Tests the actual git worktree/commit and validation path without
        # pretending the process sandbox was available on this host.
        def synthetic(command, task, **kwargs):
            self.assertIn("--unshare-all", command)
            self.assertIn("--clearenv", command)
            self.assertNotIn("/etc", command)
            self.assertEqual(task, runner.FIXTURE_TASK)
            tree = Path(command[command.index("--bind")+1])
            self.assertEqual(list(p.name for p in tree.iterdir()), ["README.md"])
            (tree / "README.md").write_bytes(runner.EXPECTED_README)
        result = runner.run_fixture(self.state, task=runner.FIXTURE_TASK, job_id=self.job, execute=synthetic)
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["branch"], "faceboard-job-"+self.job)
        self.assertRegex(result["commit"], r"^[a-f0-9]{40}$")
        self.assertIsNone(result["prUrl"])
        self.assertEqual(list(self.state.iterdir()), [])
        with self.assertRaises(runner.RunnerError) as error:
            runner.run_fixture(self.state, task="unknown", job_id=self.job, execute=synthetic)
        self.assertEqual(error.exception.code, "not_approved")

    def test_broker_denies_unexpected_files_symlinks_bad_diff(self):
        def extra(command, task, **kwargs):
            tree = Path(command[command.index("--bind")+1])
            (tree / "README.md").write_bytes(runner.EXPECTED_README)
            (tree / "other").write_text("x")
        def invalid(command, task, **kwargs):
            tree = Path(command[command.index("--bind")+1])
            (tree / "README.md").write_bytes(b"unapproved")
        def linked(command, task, **kwargs):
            tree = Path(command[command.index("--bind")+1])
            (tree / "README.md").unlink()
            (tree / "README.md").symlink_to("/etc/passwd")
        for adapter in (extra, invalid, linked):
            with self.assertRaises((runner.RunnerError, OSError)):
                runner.run_fixture(self.state, task=runner.FIXTURE_TASK, job_id=self.job, execute=adapter)
            self.assertEqual(list(self.state.iterdir()), [])

    def test_bounded_process(self):
        cases = [
            ("import sys;sys.stdout.write('x'*10000)", {"output_limit":128}, "output_limit"),
            ("import time;time.sleep(3)", {"timeout":.1}, "timed_out"),
            ("import time;time.sleep(3)", {"cancel":lambda:True}, "cancelled"),
            ("import sys;sys.exit(5)", {}, "sandbox_or_adapter_failed"),
            ("import os,time;os.close(1);os.close(2);time.sleep(3)", {"timeout":.1}, "timed_out")
        ]
        for code, args, expected in cases:
            with self.assertRaises(runner.RunnerError) as error:
                runner.bounded_process([sys.executable, "-c", code], runner.FIXTURE_TASK, **args)
            self.assertEqual(error.exception.code, expected)
        runner.bounded_process([sys.executable, "-c", "import sys,json; assert json.load(sys.stdin)['version']==1"], runner.FIXTURE_TASK)

    def test_bwrap_real_entrypoint(self):
        # CI must run on Linux where bwrap user/network namespaces are
        # actually available. Failure is NOT treated as a skip or success.
        request = {"version":1, "task":runner.FIXTURE_TASK, "jobId":self.job}
        result = subprocess.run([sys.executable, str(BASE/"runner.py"), "--state", str(self.state)],
                                input=json.dumps(request).encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout.decode(errors="replace"))
        value = json.loads(result.stdout)
        self.assertTrue(value["ok"])
        self.assertEqual(value["status"], "succeeded")
        self.assertRegex(value["commit"], r"^[a-f0-9]{40}$")
        self.assertIsNone(value["prUrl"])
        self.assertEqual(list(self.state.iterdir()), [])

    def test_bwrap_real_isolation_negative(self):
        # An operator test adapter must see no home/credentials/network/.git,
        # and must be unable to write outside the designated writable mounts.
        adapter = self.state / "probe.py"
        adapter.write_text("""#!/usr/bin/python3
import os,sys,socket
from pathlib import Path
assert 'SECRET_FIXTURE' not in os.environ
assert Path('/home/runner').is_dir()
assert not list(Path('/home/runner').iterdir())
assert not Path('/etc/passwd').exists()
assert not Path('.git').exists()
assert not Path('/home/agent').exists()
assert not Path('/root').exists()
try:
 Path('/unexpected-host-root').write_text('x')
except OSError:
 pass
else:
 sys.exit(4)
assert {name for _, name in socket.if_nameindex()} <= {'lo'}
try:
 Path('/usr/faceboard-test-write').write_text('x')
except OSError:
 pass
else:
 sys.exit(2)
Path('README.md').write_bytes(b'# Development fixture\\nFixture verification passed.\\n')
""")
        adapter.chmod(0o700)
        old = os.environ.get("SECRET_FIXTURE")
        os.environ["SECRET_FIXTURE"] = "fixture-not-a-secret"
        try:
            result = runner.run_fixture(self.state, task=runner.FIXTURE_TASK, job_id=self.job, adapter=adapter)
        finally:
            if old is None:
                os.environ.pop("SECRET_FIXTURE", None)
            else:
                os.environ["SECRET_FIXTURE"] = old
        self.assertEqual(result["status"], "succeeded")


if __name__ == "__main__":
    unittest.main()
