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

This verifies local metadata and artifact hash without network. It does not
approve the proposal. To independently verify the current public main and
display the exact README patch and proposal digest, run:

```sh
faceboard-dev-local-worker review-diff JOB_UUID --state /private/local-trial-state --approval /private/local-approval.json
```

Only inspect this result in a trusted operator terminal. Review-diff fetches
only the already approved public repository anonymously. It does not read
GitHub credentials, send data to a model or publish anything. If main has
changed, start a new, explicitly approved job against the new commit.

After the human user separately approves that exact patch and digest for
publication, use either the dedicated broker credential directory or explicit
reuse of the operator's existing GitHub CLI login:

```sh
faceboard-dev-local-worker publish JOB_UUID --state /private/local-trial-state --approval /private/local-approval.json --approved-digest REVIEWED_DIGEST --credential-directory /private/broker
```

```sh
faceboard-dev-local-worker publish JOB_UUID --state /private/local-trial-state --approval /private/local-approval.json --approved-digest REVIEWED_DIGEST --use-existing-gh-auth --gh-path /absolute/trusted/path/to/gh
```

Replace the illustrative paths, UUID and digest with the reviewed values.
A dedicated broker token is preferred; it must be in a mode-0600 file named
`token` inside a private mode-0700 directory. The existing personal login
option is deliberately explicit; it can have broader permissions. The
trusted absolute path can point to a versioned Mise GitHub CLI executable,
not a symlink or shim. Do not print, copy or pass the token as a command
argument. See `common/dev-trial/PUBLISH.md` for the fixed broker boundary.

The operator publication entrypoint independently verifies the repository,
base, exact artifact and README patch again. It creates only the approved
new branch and PR, never a merge, deployment, release or credentials change.
There is no publication operation in the voice/model helper.

On verified publication, a private receipt is retained under
`/private/local-trial-state/publications/JOB_UUID.json`. The worker can
report `published` and the verified PR URL for that job. Until a verified
receipt exists, `awaiting_review` with `prUrl:null` is not confirmation
of any GitHub write. If an uncertain failure occurs, review the branch
and PR manually before trying again; never assume an error means no write.

The v1 install manifest is fixed for this first released build. An operator
who privately installed a different prerelease v1 must not overwrite it:
the current installer refuses differing content. A future upgrade requires
its own reviewed versioned installation and switch procedure. Keep job
state, approvals, credentials and receipts outside the installed bundle.

If the reviewed Mise executable has a group-writable ancestor, do not change
permissions on the shared Mise installation. The operator may stage the exact
reviewed binary as `gh` in a private, owner-only directory, verify it is
byte-identical (for example, use `cmp -s` or compare SHA-256), and pass that
absolute path. No GitHub credential is copied or printed. A changed or
unverified binary must not be used.

## Verified npm tarball staging

An npm consumer tree can have group-writable directories or files when the
user's umask is 002. The default installer deliberately refuses those
sources. Do not change that tree's permissions or relax the installer.
A reviewed standalone launcher can verify the exact distribution tarball and
stage only the fixed installer and its required modules in temporary private
directories before using the existing immutable installer.

Obtain the launcher through an independently trusted source (for example,
the exact reviewed Git commit in a safely owned, non-group-writable
checkout). Do not execute a launcher from the group-writable npm tree and
expect it to verify itself. Obtain the exact reviewed release's full
`dist.integrity` separately from the trusted npm registry or release
verification. Supply that SHA-512 SRI, not a digest computed only from the
untrusted local archive.

From a trusted terminal, with the exact archive and integrity already
confirmed, the single apply command is:

```sh
/usr/bin/python3 -I -B /trusted/faceboard-setup/common/dev-local/install-verified.py \
  --tarball /absolute/path/to/faceboard-setup-VERSION.tgz \
  --integrity 'sha512-EXACT_REVIEWED_NPM_INTEGRITY' --apply
```

Without `--apply`, the launcher verifies and validates the archive and
returns a fixed report, with no persistent changes. It never downloads or
updates packages itself. The archive may have a group-write bit, but only the
exact verified private snapshot is used. Linked files, path traversal,
duplicate entries, nonregular entries, unexpected package identity, excessive
archive size, and digest mismatch are rejected. The launcher runs the
existing reviewed installer using private source, not the installed npm
tree. Existing destinations and commands must be unchanged and safely owned.
An unsafe destination such as a group-writable `~/.local/bin` is still
refused; no chmod or overwrite is attempted. No worker starts automatically.
