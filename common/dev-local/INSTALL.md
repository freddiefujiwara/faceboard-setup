# Optional local README development install

`faceboard-setup dev-local` is a dry run. It does not read credentials,
create directories or start anything. Use `faceboard-setup dev-local --apply`
only on a reviewed Linux device with the desired unprivileged account.

The installer places the reviewed fixed Python modules in
`~/.local/share/faceboard-dev-local-v1` (private directories/files) and two
user-only command wrappers under `~/.local/bin`:

- `faceboard-dev-local-worker` — trusted operator starts this process manually
- `faceboard-dev-local-job` — bounded local request/status/cancel helper

Neither fixture commands nor existing browser/voice configuration is changed.
The installer creates no service, timer, job, model key, GitHub token, approval
or socket. An existing changed module or command, unsafe permissions, or a
symlink/conflict causes the installer to refuse; it never overwrites it. Job
state and private credentials must be stored separately from the installed
reviewed modules, not within this immutable bundle. An updated bundle needs a separately reviewed versioned upgrade; this first installer does not overwrite installed code.

## Operator starts the local worker explicitly

Before doing so, approve the exact public repo, main commit, README edit, model
read and model cost. Use a private operator approval file (0600), a dedicated
private state directory, and a separately prepared private model directory
(0700) containing `model.json` and `api-key` (both 0600). Alternatively, supply `--use-existing-gemini-key` to read only the existing private Faceboard key from the invoking operator’s standard home; no key copy is made and no raw api-key file may be present. The model directory still needs model.json. No credentials are passed in arguments or environment. Do not use a production approval merely to
test the install; even an authorized request may use model quota and fetch GitHub.

The operator invocation, with privately prepared paths, is:

```sh
faceboard-dev-local-worker \
  --state /private/local-trial-state \
  --approval /private/local-approval.json \
  --model-directory /private/model
```

The default socket is `$XDG_RUNTIME_DIR/faceboard-dev-local-jobs.sock` under the
operator's private runtime directory. The existing fixture socket
`faceboard-dev-jobs.sock` is not contacted. Discover only:

```sh
faceboard-dev-local-job discover
```

The helper only accepts fixed operations. It never publishes a PR or changes
credentials. The local worker can prepare a bounded README proposal after
the operator's exact approved request, and returns `awaiting_review` and
`prUrl:null` until separate operator review. Existing fixture and local README
jobs must use distinct state directories.

For a verified local proposal, the operator-only review command is:

```sh
faceboard-dev-local-worker review JOB_UUID --state /private/local-trial-state --approval /private/local-approval.json
```

This verifies local metadata and artifact hash. It does not separately fetch
the public repository or publish. The trusted independent review and publication
entrypoint, also installed as private reviewed source (not exposed to the
helper/model), is `dev-trial/publish_trial.py` in the installed bundle. Follow
the existing `common/dev-trial/PUBLISH.md` procedure, using the job's private
`local-artifacts/JOB_UUID` directory and its `approval.json`, `proposal.json`
and thin bundle. A real PR requires independently reviewed diff and explicit
digest approval; do not publish solely on an `awaiting_review` status.
