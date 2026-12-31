# Operator-only trial publication

This is separate from preparation and voice. The operator gives the exact
private approval file, proposal result, bundle state location and digest
after reviewing the actual README patch. The default dry run only
checks the private inputs and artifact digest; it does not use network or
credentials.

```sh
python3 common/dev-trial/publish_trial.py --approval /private/approval.json --proposal /private/result.json --state /private/state --approved-digest REVIEWED_DIGEST
```

Only after the user separately authorizes the prepared change and real
GitHub PR creation, supply `--apply --credential-directory /private/broker`.
That directory must be mode 0700 with a mode-0600 dedicated installation
token file named `token`. Prefer this narrow credential; never share the token with the model. The broker independently fetches the same approved
public main, imports the thin Git bundle, checks source base, commit,
parent, README diff and checks, and invokes the fixed trusted GitHub
transport. The exact GitHub PR URL must be returned and validated. No
merge, deployment or release is implemented. If a base or branch changes,
the operation refuses or stops; an already-created branch remains for
review. No actual publication has been executed in the validation suite.

Before the user approves the proposal digest, use the read-only `--review`
mode (no token needed, only the already approved public repository fetch).
It returns the independently verified README diff and exact proposal digest
for human review. It never publishes a branch. Review is not approval.
Use `--approved-digest` only after the user has approved that exact diff.

## Optional existing personal GitHub CLI login

Only the trusted human operator, after approving the exact diff, may explicitly
choose to reuse their existing GitHub login instead of a dedicated token file.
This potentially has broader permissions. The broker still only creates the
approved new branch and PR on the approved repository. It cannot merge or deploy.

Supply `--apply --use-existing-gh-auth --gh-path /absolute/trusted/path/to/gh`
alongside the approved digest. The path must name an executable regular file
owned by the operator or root; symbolic links and unsafe writable ancestors
are rejected. A versioned Mise binary path is supported; no PATH search or
Mise shim is used. The account is fixed to freddiefujiwara on github.com.
The broker captures `gh auth token --hostname github.com --user freddiefujiwara
--no-refresh` internally, only after independent verification. It uses the
operator's standard GitHub CLI configuration, never inherited GH_TOKEN,
and does not print or persist a token copy. If the existing login cannot
provide a valid credential, it fails closed without a login or token refresh.
Do not run the token command separately or share its output.
