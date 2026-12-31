# Surface-local README worker (opt-in)

This is independent of the synthetic fixture worker. It accepts only one
operator-approved public README task, bound to one repo alias, exact
repository, exact main SHA, exact task, and private state. It does not
execute repository code or shell/model-supplied commands. No PR is
created, no branch is pushed, no merge/deploy/release occurs. A verified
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
