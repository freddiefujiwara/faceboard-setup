# Surface-local README worker (opt-in)

This is independent of the synthetic fixture worker. It accepts only one
operator-approved public README task, bound to one repo alias, exact
repository, exact main SHA, exact task, and private state. It does not
execute repository code or shell/model-supplied commands. The socket
worker never creates a PR or pushes a branch. No merge/deploy/release
occurs. A verified
artifact is reported as `awaiting_review` with a null PR URL. Use a
separate operator review/approval before any publication.

Before starting, the operator must explicitly authorize public repository
fetch, disclosure of that public README/task to the chosen model, and
model API cost. Create a dedicated private mode-0700 model directory
with mode-0600 `model.json` (exact `{"version":1,"model":"<approved Gemini model>"}`)
and mode-0600 `api-key` containing the dedicated model key. This worker
uses the existing bounded Gemini transport only after an accepted job;
startup and discover make no model/network request. Never print the key.
Alternatively, the operator may explicitly supply
`--use-existing-gemini-key` to read the existing
`~/.config/faceboard/gemini-key.json` (exact `{"apiKey":"..."}` private file,
checked ownership/mode/link count). In that mode the private model
directory still needs `model.json`, but must not contain `api-key`.
No persistent key copy, environment-configured credential path or key
logging is used. The approval of API processing and cost is still required.

The private mode-0600 approval file must be exactly:

```json
{"version":1,"mode":"local-readme","repoAlias":"trial","repo":"freddiefujiwara/trial-fixture","branch":"main","baseSha":"1111111111111111111111111111111111111111","task":"Exact approved README task.","path":"README.md","allowPublicFetch":true,"allowModelRead":true,"allowModelCost":true}
```

The above is a placeholder example, not an authorization. Use the
actual reviewed public repository and exact current base SHA; an
unapproved task/alias, stale source, invalid README, model/tool error,
failed verification or cancellation produces no proposal. Repo aliases
start with alphanumeric and may contain alphanumeric, underscore or
hyphen (max 48 characters). The one-line task is exact and at most 512
UTF-8 bytes. Use a new approval and separate state directory for any
retry: the private state accepts exactly one job and records an
approval digest. Repeated request IDs return the prior job; a new
request ID cannot repeat API spending under the same approval.

Run the reviewed operator-installed executable (non-root):

```sh
faceboard-dev-local-worker --state /private/local-state --approval /private/approval.json --model-directory /private/model
```

It serves the independent private runtime socket
`faceboard-dev-local-jobs.sock`. The existing fixture service/socket is
unchanged. `faceboard-dev-local-job discover` advertises mode
`local-readme`; submit reads JSON from stdin, status/cancel accept only
a UUID. Status outputs fixed summaries and never returns model output,
README text, secrets, arbitrary links, or a real PR.

An operator (not the voice/socket API) can inspect verified proposal
metadata and bundle checksum without network or publication:

```sh
faceboard-dev-local-worker review JOB_UUID --state /private/local-state --approval /private/approval.json
```

The durable artifact directory is
`/private/local-state/local-artifacts/JOB_UUID/` (mode 0700), containing
mode-0600 `approval.json` (exact trial approval assigned to worker job ID),
`proposal.json` (exact prepare_trial result), and `JOB_UUID.bundle`.
Existing independent `publish_trial.py --review` can later re-acquire
the exact approved public base and inspect the actual Git diff, using
these three inputs. That network review is separate; publication is
still separately authorized. This worker's review does not re-fetch
and only checks durable proposal metadata and the bounded bundle hash.

Worker cancellation, timeout, partial/stale artifacts and restart are
fail-closed. The underlying public Git fetch and model loop enforce
their existing bounded operations and fixed scope. A dedicated low-
privilege identity and OS-level disk/process quotas are recommended for
real source fetch. No test makes live API/GitHub requests: local Git
and synthetic model responses exercise actual proposal preparation;
cross-repo adapter CI exercises real subprocesses and Unix socket.

## Separate operator review and publication

After the worker returns `awaiting_review`, an operator may independently
re-fetch the exact approved public base and inspect the checked README
diff. This is a separate read-only network review, not a model or socket tool:

```sh
faceboard-dev-local-worker review-diff JOB_UUID --state /private/local-state --approval /private/approval.json
```

Only after reviewing the exact proposal digest and obtaining explicit
approval for branch push and PR creation, the operator can use the
separate publication command. Select exactly one credential mode:

```sh
faceboard-dev-local-worker publish JOB_UUID --state /private/local-state --approval /private/approval.json --approved-digest EXACT_SHA256 --use-existing-gh-auth --gh-path /usr/bin/gh
# or replace the auth flags with --credential-directory /private/github-credential
```

The dedicated credential directory must be private mode 0700 with a
mode-0600 `token` file. Existing gh authentication is opt-in only.
There is no model access, shell command input, merge, release or deploy
on this path. Publication independently reacquires the current exact
base and validates the thin bundle, commit, README-only diff, proposal
digest and actual remote branch/PR through the existing broker.

Only after verified PR creation does the operator command atomically
write a mode-0600 receipt in
`/private/local-state/publications/JOB_UUID.json`. This binds the job,
repo, base, commit, branch, approved proposal digest, bundle SHA-256,
and exact verified GitHub PR URL with a canonical SHA-256
`receiptDigest`. The checksum detects accidental corruption or
modification of any field, including the URL. It is not a signature or
protection against a malicious process already running as the same
trusted UID; private owner/mode and the operator trust boundary remain
required. The worker validates the receipt against the original private
approval and artifact before showing read-only `published` status and
the exact matching repository PR URL. Invalid receipts fail closed.
The underlying job record remains `awaiting_review`; review metadata
is unchanged. Status, cancel and repeated submit cannot publish, and
repeat operator publication with an existing verified receipt returns
it without another remote write or credential lookup. Publication is
serialized by a separate private lock.
