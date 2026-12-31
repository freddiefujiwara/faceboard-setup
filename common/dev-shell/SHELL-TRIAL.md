# Offline approved candidate trial

This first milestone is **not a general shell** and never runs repository
programs, scripts, tests, package installers, model calls or network requests.
There is no model tool, daemon, push, commit, or publication. An operator
provides a reviewed local bare Git repository and candidate text. The
repository label and public provenance are operator assertions; this offline
runner verifies the exact Git commit SHA but cannot certify GitHub origin.
Prepare the fresh bare repository with Git's default core config only and
private mode, import public objects without hardlinks, alternate stores or
remote config, and keep it under the operator's exclusive control throughout
the trial. Do not use private repositories or unreviewed local mirrors.

The approval and candidate are private regular files (mode 0600, same UID),
and the source bare directory is private (0700). Approval example (replace
SHA and digest with actual values):

```json
{"version":1,"repo":"freddiefujiwara/example","baseSha":"<40 hex>","allowPublicSource":true,"maxFileBytes":16384,"files":["README.md"],"changes":{"README.md":"<64 hex SHA256 of exact candidate bytes>"},"checks":[{"id":"readme-text","path":"README.md"}]}
```

Candidate:

```json
{"version":1,"files":{"README.md":"# Updated\n"}}
```

```sh
faceboard-setup dev-shell trial --approval /absolute/private/approval.json --source /absolute/private/bare --candidate /absolute/private/candidate.json
faceboard-setup dev-shell trial --approval /absolute/private/approval.json --source /absolute/private/bare --candidate /absolute/private/candidate.json --apply
```

Dry-run validates exact candidate approval (no source read). Apply requires
the existing readiness check and the stricter actual sandbox: separate
user/PID/network namespaces, no network interfaces except loopback, no
credentials, no host writable work mount, capability drop and disabled
nested user namespaces verified inside. Input is a bounded read-only JSON
of just allow-listed, regular UTF-8 Git blobs and operator-approved candidate
bytes. The trusted wrapper writes exact candidates to a 2 MiB tmpfs and
checks the complete directory tree and bytes before and after parsing. No
symlinks/hardlinks or extra outputs are accepted. /usr is read-only; no
Mise home is mounted. Other writable temporary mounts retain the existing
16 MiB tmpfs limits. Existing process wall/CPU/address-space/file-size/
open-file limits apply; no arbitrary programs are executed and no claim of
a hard process-count or aggregate memory/CPU cap is made.

Fixed check IDs (one or more per file, every file must have a check):
readme-text (.md; newline/trailing whitespace),
python-syntax (.py; AST only), node-syntax (.js; commonjs stdin parse),
node-module-syntax (.mjs; ESM stdin parse). Node uses only /usr/bin/node
when requested and never executes candidate code. There is no package
resolution or project test execution.

Success: dry_run or verified. Verified includes exact base SHA, changed
paths, check IDs, a SHA256 proposal digest binding before/after content
hashes and approved check list. This is a local verification result only,
not publication approval or a durable proposal. No source writes.
Failure codes are limited to approval_invalid, candidate_invalid,
source_invalid, unprivileged_required, isolation_unavailable,
runtime_unavailable, sandbox_checks_failed. Output does not contain
candidate source, process logs or credentials. Unsupported isolation
always fails closed; no fallback to host execution.

The source is bounded to 64 MiB metadata total and 4096 entries, and Git
uses fixed operations, finite output/time (30 seconds for the source read sequence) and cleaned config. Source
must be exclusively held by the trusted operator: same-UID concurrent
modification is not a supported trust boundary.
