# Unwired trusted GitHub publication scaffold

This module has no CLI, worker wiring, automatic credential lookup, or
default publication. A trusted operator must supply a dedicated scoped
GitHub credential and a private broker home, the independently verified
local checkout, approved digest from the proposal contract and an
explicitly registered repository. Never supply existing broad
credentials or expose the token to the model or sandbox.

The broker independently checks the current remote main SHA. It creates
only the exact approved job branch, using an empty expected-ref lease
(create-only; no existing branch can be force-overwritten). It verifies
the exact resulting commit, rechecks main, then finds or creates the fixed
PR and verifies repository, base SHA, branch, head SHA and URL. No merge,
release, deployment or arbitrary API calls are supported. If main changes
after branch creation, it stops without opening a PR; the branch remains
for review. Git and gh output and runtime are bounded; private detail is
not logged.

Tests inject a synthetic subprocess transport and assert the literal
Git/gh commands, credentials isolated from argv, repeated submissions,
stale base and conflicting branch rejection. No real GitHub write,
existing credentials, API keys, or user repository is accessed. Actual
publication requires separate explicit approval and a least-privilege
GitHub App installation scoped to the exact repository.
