# Remote development-job fixture transport (SSH)

Optional prototype. It does not provision SSH, authorize keys, access
any device, or run a real repository. This transport carries the
existing fixed fixture-only worker protocol over a single SSH request.
It is not a remote shell and cannot choose a destination or execute a
command from model input.

## Provider-side CLI

Install the reviewed client and `protocol.py` adjacent to each other.
The executable is `faceboard-dev-remote`. Its isolated Python shebang loads only the adjacent protocol module. Install both files in an owner-controlled directory (e.g. a private package directory, symlink only the executable from the command path). Its operations and output
match the local fixture helper: `discover`, `submit` (bounded JSON
stdin: repoAlias, task, requestId), `status JOB_UUID`, `cancel JOB_UUID`.
Only the exact approved synthetic fixture task is permitted. The client
pins a single operator-configured destination in its service account's
passwd home directory; no HOME, ssh config or agent override is accepted.

Operator config (do not create on a real host until authorized):

- `~/.config/faceboard/dev-remote/` mode 0700, owned by service user.
- `config.json` mode 0600: `{"version":1,"host":"worker.example.invalid","user":"faceboard-worker","port":2222}`
- `identity` mode 0600: a dedicated private key scoped to the forced
  command only. Never share the ordinary user's existing SSH key/agent.
- `known_hosts` mode 0600: a single exact verified Ed25519 host key line,
  e.g. `[worker.example.invalid]:2222 ssh-ed25519 <VERIFIED_KEY>`.
  Verify the full host key through a trusted independent channel.
  No wildcard/unverified key, ssh-keyscan trust-on-first-use,
  password fallback or automated host registration.

OpenSSH runs with fixed arguments, explicit key+known-hosts paths,
strict host key checking, no inherited environment/agent/config,
no automatic key updates, proxy/jump, control sockets, TTY, port/agent/X11
forwarding or local commands. The only remote command string is
`faceboard-dev-rpc-v1`. stdout+stderr are bounded, logs discarded, and
requests time out. Status and summaries are checked against the fixed
fixture contract; no remote arbitrary output or URL reaches the model.

## Dedicated ze-side forced command

The operator should review a separate deployment and isolated,
unprivileged service identity. Install the worker, bridge and
protocol code read-only to the service account from a trusted release.
The worker must listen on the exact private Unix socket
`/run/user/<service uid>/faceboard-dev-jobs.sock`. The actual bridge
ignores remote path/env settings, refuses any unexpected original
command and validates the exact bounded request. Its only operation is
to relay that fixed request to the private socket. No OS shell command
is accepted or executed as data.

Use a dedicated public key with the authorized_keys entry (schematic,
never substitute untrusted strings):

```
restrict,command="/usr/bin/python3 -I /approved/read-only/dev-remote/remote_bridge.py" ssh-ed25519 <DEDICATED_PUBLIC_KEY>
```

The dedicated service must have no broad shell/login path for this key,
no unreviewed authorized keys, forwarding, agent, PTY, user rc, user
env, or password authentication. Configure dedicated-account SSH
restrictions independently; do not alter system sshd or existing user
keys without authorization. No actual ze or Surface changes are made here.
The loopback test creates a temporary test server config only.

## Tests

```sh
python3 tests/dev-remote-test.py -v
```

The tests exercise an actual subprocess fixture for command construction,
stdin/response validation, forced bridge dispatch, config/host pin
rejections, environment filtering, output/timeout limits. They do not
claim SSH authentication occurred.

On disposable Ubuntu CI only, install openssh-server (if missing) and
ensure the package's standard /run/sshd directory exists. Run:

```sh
python3 tests/dev-remote-sshd-test.py -v
```

This independent full integration must run after the local worker module
is present. It creates throwaway keypairs, a private ephemeral worker,
a dedicated localhost-only sshd config/port, a test-only forced command
wrapping the production bridge function with a temporary socket, and
then exercises real SSH, submission/status/idempotency, wrong-command
rejection, and wrong-key rejection. It assumes the disposable runner's
existing user can be authenticated with a public key via PAM, and
`sudo -n` for the private sshd server process. It never changes real
authorized_keys, system sshd config, accounts, or services.
A platform denying local Unix sockets cannot pass this test; do not
skip or replace it with a mock for real deployment claims.
