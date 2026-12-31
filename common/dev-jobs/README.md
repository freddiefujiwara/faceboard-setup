# Development job fixture worker

Local Unix socket only. This **fixture mode is not an autonomous shell or
GitHub runner**. No GitHub or model credentials, remote URL, arbitrary
commands or production repo are used. It demonstrates idempotent
submission, status, cancellation, an isolated temporary README change
and verification. `prUrl` is always null. Jobs persist terminal status
and a restart marks an unfinished job interrupted.

Run as a dedicated unprivileged desktop/service user. Choose private
paths; the runtime and state directories must be mode 0700, approval
mode 0600. A server operator must explicitly create an approval scoped
to the exact repo alias and task. The only accepted mode is fixture.

```sh
umask 077
mkdir -m 700 "$HOME/dev-jobs-state"
printf '%s\n' '{"version":1,"mode":"fixture","repoAlias":"fixture","task":"Append the approved fixture README line and verify it."}' > "$HOME/dev-jobs-approval.json"
python3 worker.py --socket "$XDG_RUNTIME_DIR/faceboard-dev-jobs.sock" --state "$HOME/dev-jobs-state" --approval "$HOME/dev-jobs-approval.json"
```

In another terminal with the same private runtime:

```sh
./faceboard-dev-job discover
printf '%s\n' '{"repoAlias":"fixture","task":"Append the approved fixture README line and verify it.","requestId":"0825cc59-f014-4ad0-9e09-951cc0a1ba7d"}' | ./faceboard-dev-job submit
./faceboard-dev-job status JOB_UUID
./faceboard-dev-job cancel JOB_UUID
```

No token is exposed in args or output. Submit reads only a bounded JSON
request on stdin; requestId is a UUIDv4. Duplicate request IDs return the
same job, one job may be active at once, and up to 100 jobs are retained.
The socket checks owner/mode and an existing socket is refused.
The fixture only creates a disposable README under its job folder;
no arbitrary user data or shell is passed into it. The worker uses a
cooperative deadline for this finite local fixture, not a process-kill
sandbox. Future CLI execution requires a separate isolated worker and
enforced process limits before handling any real repository. Connecting
Surface to ze requires a separately authorized transport; do not expose
this Unix socket on an unauthenticated network service.
