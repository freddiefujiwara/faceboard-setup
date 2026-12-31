# Local README worker v3 migration

The v3 optional worker keeps the v2 approval, job record, review receipt and
private Unix socket contract. It supports a larger bounded README trial and
reports fixed failure codes to stderr without model or credential data.

For an existing installed v2 helper:

```sh
faceboard-setup dev-local-v3 --apply
```

Or use the independently trusted exact-integrity launcher with the new
package tarball, its full SHA-512 integrity, `--variant v3`, and `--apply`.
The installer stages an independent, immutable
`~/.local/share/faceboard-dev-local-v3` bundle. It installs only
`~/.local/bin/faceboard-dev-local-worker-v3`. It does not modify the existing
v2 bundle, wrappers, approvals, state, service, or credentials. It does not
start the worker. On a fresh device, install the v2 client first.

Stop the existing v2 worker before starting v3 with the same approved
arguments. The original `faceboard-dev-local-job-v2` client works against
v3; do not run two workers on the same state/socket. Use the v3 worker
command for explicit operator review and publication. To roll back, stop
v3 and select the old worker executable instead. Never reuse a terminal
failed job as a retry: a new authorized trial needs a distinct private
approval and state. Job submission never writes a remote branch or PR.

The worker now supports public README files up to 16 KiB. It checks the
base commit and size before sending any model request. The approved
README trial is limited to 8 model steps / 60 seconds, 512 KiB of request
history, 64 KiB per response and 8192 output tokens per request. Other
files never enter the model context.

Failure diagnostics have exactly the fixed form
`faceboard-dev-local-failure <code>` (for example `stale_base`,
`readme_limit`, `model_rate_limited` or `internal_error`). They do not
include request text, response bodies, credentials, file contents, URLs
or traceback data. The job's existing bounded status remains unchanged.
