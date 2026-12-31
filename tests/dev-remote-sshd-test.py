#!/usr/bin/env python3
"""Real loopback sshd + worker fixture. Run only on a disposable Linux CI runner.
Requires openssh-server and /run/sshd; sudo -n is used only for the isolated
loopback sshd process, never to change accounts, keys, system config or services.
"""
import pwd
import importlib.machinery
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "common/dev-remote"
WORKER = ROOT / "common/dev-jobs/worker.py"
sys.path.insert(0, str(BASE))
import protocol
loader = importlib.machinery.SourceFileLoader("remote", str(BASE/"faceboard-dev-remote"))
spec = importlib.util.spec_from_loader("remote", loader)
remote = importlib.util.module_from_spec(spec)
loader.exec_module(remote)


def keygen(path):
    subprocess.run(["/usr/bin/ssh-keygen","-q","-t","ed25519","-N","","-f",str(path)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    path.chmod(0o600)


class SSHDTest(unittest.TestCase):
    def test_forced_command_and_real_worker(self):
        self.assertTrue(WORKER.is_file(), "merge fixture worker before this integration test")
        self.assertNotEqual(os.getuid(), 0)
        account = pwd.getpwuid(os.getuid())
        user = account.pw_name
        # StrictModes checks every ancestor of authorized_keys; /tmp is
        # world-writable even when the test subdirectory itself is 0700.
        # Use a disposable subdirectory under the CI account's real home.
        with tempfile.TemporaryDirectory(prefix=".faceboard-sshd-", dir=account.pw_dir) as name:
            root = Path(name)
            folder = root/"operator"; folder.mkdir(mode=0o700)
            keygen(folder/"identity")
            keygen(root/"host")
            approval = root/"approval"
            approval.write_text(json.dumps({"version":1,"repoAlias":"fixture","task":protocol.FIXTURE_TASK,"mode":"fixture"}))
            approval.chmod(0o600)
            sock = root/"worker.sock"
            worker = subprocess.Popen([sys.executable,str(WORKER),"--socket",str(sock),"--state",str(root/"state"),"--approval",str(approval)],
                                      stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"})
            daemon = None
            log_path = root / "sshd.log"
            log = log_path.open("wb")
            log_path.chmod(0o600)
            try:
                for _ in range(100):
                    if sock.exists() or worker.poll() is not None: break
                    time.sleep(.02)
                self.assertTrue(sock.exists())
                # SSH forced command is test-only, maps to the production bridge
                # function with isolated temporary socket rather than touching
                # the runner's actual /run/user/<uid> service location.
                script = root/"forced"
                script.write_text(f"""#!/usr/bin/python3
import os,sys
from pathlib import Path
sys.path.insert(0,{str(BASE)!r})
from remote_bridge import bridge
from protocol import MAX,encode
sys.stdout.buffer.write(encode(bridge(sys.stdin.buffer.read(MAX+1),os.environ.get('SSH_ORIGINAL_COMMAND'),Path({str(sock)!r}))))
""")
                script.chmod(0o700)
                authorized = root/"authorized_keys"
                authorized.write_text(f'restrict,command="{script}" '+(folder/"identity.pub").read_text())
                authorized.chmod(0o600)
                with socket.socket(socket.AF_INET) as s:
                    s.bind(("127.0.0.1",0)); port = s.getsockname()[1]
                pin = (root/"host.pub").read_text().split()[:2]
                (folder/"known_hosts").write_text(f"[127.0.0.1]:{port} {' '.join(pin)}\n")
                (folder/"config.json").write_text(json.dumps({"version":1,"host":"127.0.0.1","user":user,"port":port}))
                for file in (folder/"known_hosts",folder/"config.json"): file.chmod(0o600)
                sshdcfg = root/"sshd_config"
                sshdcfg.write_text(f"""ListenAddress 127.0.0.1
Port {port}
HostKey {root/'host'}
PidFile {root/'sshd.pid'}
AuthorizedKeysFile {authorized}
AllowUsers {user}
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
AuthenticationMethods publickey
PubkeyAuthentication yes
UsePAM yes
StrictModes yes
PermitUserEnvironment no
PermitTTY no
DisableForwarding yes
X11Forwarding no
AllowTcpForwarding no
AllowAgentForwarding no
GatewayPorts no
PermitTunnel no
PrintMotd no
LogLevel VERBOSE
""")
                sshdcfg.chmod(0o600)
                # This process is a disposable private server, not system sshd.
                daemon = subprocess.Popen(["sudo","-n","/usr/sbin/sshd","-D","-e","-f",str(sshdcfg)],stdout=subprocess.DEVNULL,stderr=log)
                for _ in range(100):
                    if daemon.poll() is not None: break
                    try:
                        with socket.create_connection(("127.0.0.1",port),timeout=.1): break
                    except OSError: time.sleep(.05)
                command = remote.ssh_command(folder)
                discover = remote.cli_request(["discover"])
                self.assertEqual(protocol.public_response(remote.exchange(command,discover)),{"ok":True,"devJobs":True,"mode":"fixture"})
                request = remote.cli_request(["submit"],json.dumps({"repoAlias":"fixture","task":protocol.FIXTURE_TASK,"requestId":str(uuid.uuid4())}).encode())
                first = remote.exchange(command,request)
                self.assertTrue(first["ok"])
                job_id = first["job"]["jobId"]
                self.assertEqual(remote.exchange(command,request)["job"]["jobId"],job_id)
                for _ in range(20):
                    result = remote.exchange(command,remote.cli_request(["status",job_id]))
                    if result["job"]["status"] in {"succeeded","failed","cancelled","timed_out","interrupted"}: break
                    time.sleep(.05)
                self.assertEqual(result["job"]["status"],"succeeded")
                # Wrong shell command reaches only forced bridge and is denied.
                denied = remote.exchange([*command[:-1],"echo NEVER"],discover)
                self.assertEqual(denied,protocol.unavailable())
                # A generated but different host key is rejected by the pin.
                keygen(root/"wrong-host")
                wrong_pin=(root/"wrong-host.pub").read_text().split()[:2]
                (folder/"known_hosts").write_text(f"[127.0.0.1]:{port} {' '.join(wrong_pin)}\n")
                with self.assertRaises(ValueError):
                    remote.exchange(remote.ssh_command(folder),discover)
            except Exception:
                # Emit only fixed diagnostic categories, never raw SSH logs
                # (they may include ephemeral fingerprints, paths or names).
                log.flush()
                evidence = log_path.read_bytes()[-32768:].lower()
                categories = {
                    b"bad ownership or modes": "strict_modes",
                    b"accepted publickey": "pubkey_accepted",
                    b"failed publickey": "pubkey_failed",
                    b"not allowed because account": "account_denied",
                    b"pam": "pam",
                    b"unable to negotiate": "negotiation_failed",
                    b"starting session: forced-command": "forced_command_started",
                    b"permission denied": "permission_denied",
                    b"fatal": "fatal",
                    b"bad configuration": "bad_configuration",
                    b"server listening": "listening",
                    b"connection closed": "connection_closed",
                }
                found = sorted(category for pattern, category in categories.items() if pattern in evidence)
                print("SSHD fixture diagnostics:", ",".join(found) or "no_known_category",
                      "daemon_status:", "not_started" if daemon is None else
                      "running" if daemon.poll() is None else "exited", file=sys.stderr)
                raise
            finally:
                if daemon and daemon.poll() is None:
                    daemon.terminate()
                    try: daemon.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        # sudo relays SIGTERM; fail rather than broad process kills.
                        daemon.kill(); daemon.wait(timeout=5)
                log.close()
                if worker.poll() is None:
                    worker.terminate(); worker.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
