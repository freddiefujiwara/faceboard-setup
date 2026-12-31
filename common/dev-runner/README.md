# Development runner: local Git fixture

This is a second, independent stage of the Faceboard development-job
experiment. It is not a general agent executor and is not connected to
the worker or a user repository yet. It creates a disposable, local
Git source fixture, clones it and creates a unique job branch/worktree,
exports only the approved README to a separate sandbox directory,
runs a fixed bundled adapter, checks the exact approved diff, runs
fixed Git validation and commits locally. The source fixture is
unchanged. The branch and commit are diagnostic evidence; job files
are removed after completion and there is no remote operation or PR.

## Requirements

Linux, unprivileged user, Python 3, Git, bubblewrap and util-linux
prlimit. Bubblewrap must support actual user/pid/network namespaces
on the host. If isolation fails, the job fails; there is no unisolated
fallback. Install and authorize a dedicated nonprivileged execution
identity before any deployment.

```sh
umask 077
state=$(mktemp -d)
printf '%s\n' '{"version":1,"task":"Append the approved fixture README line and verify it.","jobId":"0825cc59-f014-4ad0-9e09-951cc0a1ba7d"}' |
  python3 common/dev-runner/runner.py --state "$state"
rmdir "$state"
```

Only the exact fixture task is accepted. The runner passes task as
bounded JSON over stdin, never through executable arguments or a
shell. The adapter executable is fixed by the installed worker;
operator-installed adapters should be copied from a reviewed regular
file (not a symlink or group/world-writable executable), never chosen
by the model/API. They receive a private empty HOME and TMPDIR, no
inherited env or host credentials, a read-only minimal system runtime
(/usr and ABI compatibility directories), a private PID and network
namespace, no host /etc, /home, /root or .git, and only the dedicated
worktree export writable. The current adapter is a deterministic Python
fixture, not a model CLI. Bubblewrap is a filesystem/process isolation
boundary; writable private temp is ephemeral. Wall time (15 sec),
combined stdout/stderr (16 KiB), address space, CPU time, per-file size
and open descriptor count are bounded; output is discarded. The parent
kills the process group and the private PID namespace tears down any
descendants. Future untrusted CLI work also needs a bounded filesystem
quota, memory/cgroup process limits, audited runner image, and a
narrow, separately authorized model transport; network is not enabled
here. Git commands happen only in the trusted broker with a clean
environment, disabled hooks/global config/credential helper and local
file protocol only. No branch is pushed or merged.

## Test

```sh
python3 tests/dev-runner-test.py -v
```

The full suite must run on an environment that supports bubblewrap.
Tests exercise real local Git worktree/commit, exact diff/path rejection,
timeout/cancellation/output cap, an actual subprocess entry point, and
an actual sandbox probe for empty home, no secret env/host filesystem,
no Git metadata, private network namespace and write rejection.
The test-only injected executor isolates broker tests from the
namespacing constraint; it is never exposed in CLI or API. A CI host
that cannot create the namespace must fail rather than skip isolation.
