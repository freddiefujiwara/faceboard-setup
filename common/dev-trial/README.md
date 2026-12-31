# Operator-only public README trial preparation

This library is deliberately not a service, CLI, worker tool or publisher. A
trusted operator must first authorize the specific public repository's current
main commit, exact README edit task, and disclosure of that public README/task
to a selected model. Until those approvals and model credentials are configured
outside this code, use only the local fixture test. No live calls are made in
this repository's tests.

Example approval **shape** (placeholders, not a live authorization):

```json
{
  "version": 1,
  "repo": "freddiefujiwara/trial-fixture",
  "branch": "main",
  "baseSha": "<approved exact 40-character SHA>",
  "jobId": "<UUIDv4>",
  "task": "<exact approved README.md edit>",
  "path": "README.md",
  "allowPublicFetch": true,
  "allowModelRead": true
}
```

`prepare_trial(private_state_dir, approval, generate=trusted_model_transport)`
acquires only anonymous, shallow, fixed HTTPS GitHub main. It refuses inherited
credentials, Git config, redirect, checkout, hooks, submodule traversal, or
arbitrary remote URLs. The caller must run as a low-privilege operator; a
separate OS-level disk/process quota is recommended for real source fetch.
Git subprocesses have time, CPU, address space, per-file and output limits.
Source size is checked after acquisition. Only an ordinary 100644 README object
(16 KiB UTF-8 maximum) is read and exposed to the bounded Gemini function loop.
No arbitrary shell, file reads, network, or publication are model tools. Exact
opaque model thought-signature parts are preserved for continuations.
The trial permits at most eight model steps, 60 seconds by default
(maximum 120 seconds), 8,192 output tokens per model response, and
64 KiB response wire data. Its request history has a separate 512 KiB
cap to allow repeated 16 KiB README reads and replacements with JSON
escaping; the synthetic fixture retains its original 64 KiB request cap.
Oversized source README blobs are rejected before any model call.

An isolated temporary bare repository constructs the new Git tree using an
alternate index. The checked nonempty diff must change README.md only and pass
`git diff --check`; the local commit's parent must be the exact approved base.
No repository code is executed or checked out. The result is a private 0600,
bounded thin Git bundle with the base commit prerequisite, SHA-256, and the
existing exact PR proposal digest. It returns `awaiting_operator_review` and
`prUrl:null`, never a fake URL. The future trusted publication broker must
independently re-acquire the exact base, verify the bundle and diff, obtain
approval of the proposal digest, and verify current remote state before any
real write. This module has no writer or automatic credential lookup.

Run `python3 -B tests/dev-trial-test.py -v`: the actual local Git fixture
independently verifies source unchanged, exact README-only commit, private
bundle, stale/invalid approval rejection, symlink refusal, whitespace failure,
and bounded model tools. The fixed GitHub URL assertion is synthetic only;
no network, actual repo, model API key, or real GitHub write is used.

The trusted operator CLI defaults to dry-run and does not access the model
directory or any network:

```sh
python3 common/dev-trial/run_trial.py --approval /private/approval.json --state /private/trial-state
```

Only after approval of the repository, task, public README model processing
and separate model API cost, create a private mode-0700 model directory with
mode-0600 `model.json` (exact `{"version":1,"model":"<chosen Gemini model>"}`)
and a mode-0600 `api-key` file containing a dedicated model key. The explicit
trusted operator `--apply --model-directory /private/model` invokes the bounded
model transport and public repository fetch. It still never creates or pushes
a PR. Do not reuse any broad credential or print the key.
