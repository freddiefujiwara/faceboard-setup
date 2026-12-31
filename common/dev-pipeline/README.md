# Synthetic development pipeline

The fixture connects the bounded synthetic Gemini tool-call loop, actual
isolated Git runner and approval-bound PR proposal. Tests use synthetic
model responses and real bubblewrap / Git. The private bundle contains
only generated fixture history and can be inspected by a trusted broker.
After an exact digest approval, the fixture publisher independently
re-verifies base, commit, parent, paths, README contents and checks; then
pushes the exact branch to a newly generated local bare Git repository and
verifies main is unchanged. It never publishes to GitHub, creates a real PR
or returns a fake PR URL.

A future real GitHub writer must obtain a narrowly scoped credential outside
the sandbox, verify a separately authorized repository/branch and current
remote base, push only the approved commit to a non-main branch without
force, then create or lookup the exact PR and verify the URL. No writer or
automatic credential access is wired here.

## Opt-in worker integration (synthetic only)

Install the independent pipeline worker and fixed local client:

```sh
faceboard-setup dev-pipeline            # dry run
faceboard-setup dev-pipeline --apply    # user-level copy; no service
```

This copies reviewed fixed modules to the private
`~/.local/share/faceboard-dev-pipeline-v1` directory, and places
`faceboard-dev-pipeline-worker` and `faceboard-dev-job` in
`~/.local/bin`. It does not replace the existing baseline worker or a
modified module, start a service, configure SSH or use credentials.
The executable wrapper uses the copied package path and isolated Python.
Dependency setup (Git, bubblewrap, Python, prlimit) is separate.

The pipeline mode is explicitly enabled by that operator wrapper
(`worker.py --pipeline-fixture` when running from the package).
Use a **separate private state directory**; baseline state is never
reinterpreted as pipeline state. Example:

```sh
umask 077
mkdir -m 700 "$HOME/dev-pipeline-state"
printf '%s\n' '{"version":1,"mode":"fixture","repoAlias":"fixture","task":"Append the approved fixture README line and verify it."}' > "$HOME/dev-pipeline-approval.json"
faceboard-dev-pipeline-worker --socket "$XDG_RUNTIME_DIR/faceboard-dev-jobs.sock" --state "$HOME/dev-pipeline-state" --approval "$HOME/dev-pipeline-approval.json"
```

Do not run baseline and pipeline workers on the same socket. The same
fixture-only local/voice protocol is used. The explicitly approved
synthetic task goes through the actual model function-call loop (fixed
synthetic responses), actual isolated Git sandbox, bundle verification,
and a privately persisted proposal. A job succeeds only after the
bundle and proposal are checked and atomically persisted. A cancelled,
failed or interrupted job has no successful artifact. Repeated request
IDs return the prior job and cannot execute again. The fixed status
summary and null PR URL are unchanged; they do not imply a real PR or
GitHub write.

A local operator can review a succeeded job (read-only, no socket or
voice/API method):

```sh
faceboard-dev-pipeline-worker review JOB_UUID --state "$HOME/dev-pipeline-state"
```

Review copies the bounded private bundle into temporary scratch,
independently checks its base, commit, exact README diff, tests and
proposal digest, then prints only the verified proposal. It performs
no publication and does not change durable artifacts. A missing,
cancelled or tampered proposal is rejected.

CI runs both deterministic cancellation/recovery and the installed
worker/client entrypoint with real Unix sockets, actual bubblewrap,
Git, durable bundle and proposal, and operator review. Local fixture
mode does not authorize real repositories, arbitrary shell commands,
model credentials, remote GitHub pushes, PRs, merges or deploys.
