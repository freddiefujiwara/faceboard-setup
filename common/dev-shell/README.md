# Isolated shell readiness

Run this fixed, read-only command as the unprivileged operator:

```sh
faceboard-setup dev-shell probe
```

It checks a temporary synthetic sandbox, not real work. It never reads or
changes a repository, API key, GitHub login, browser profile, or private
document. It does not start a service or install software. No options are
accepted after `probe`. The output is a single JSON object:

- `ready:true`, `code:"available"`: the exact synthetic isolation test passed.
- `ready:false`: no shell job may run based on this test. The fixed `code`
  reports a missing prerequisite, namespace denial, loopback denial,
  timeout, isolation failure, or an attempt to run as root. Fixed isolation failure subcodes identify inputs, namespaces, environment, private paths, mounts, work directory or network checks; no raw process data is returned.
- `apparmor` reports only the kernel user namespace restriction state:
  `restricted`, `unrestricted`, or `unknown`. It is not proof of permission
  for the executable.
- `dependencies` reports only booleans for the fixed executables bwrap,
  git, prlimit and python3. No filesystem paths or command output are returned.

Exit 0 means the synthetic test passed. Exit 1 means it did not pass.
Exit 2 means invalid invocation. The report is not a worker install, user
approval, or permission to run arbitrary shell code. Always recheck the
isolation before any future actual job.

## Ubuntu compatibility design (not an installer)

Ubuntu 24.04 and newer can restrict unprivileged user namespaces through
AppArmor. A package being installed does not prove it can create a sandbox.
Prefer the distribution-provided Bubblewrap package and its existing
reviewed policy. If the check fails, do not bypass AppArmor or enable a
non-isolated fallback.

A later administrator-reviewed deployment may use an executable-specific
AppArmor profile if the distribution policy is insufficient. That profile
must attach to the exact trusted, root-owned sandbox executable, allow only
the namespace and sandbox setup operations it needs, and enter a restricted
payload context. Check the actual installed distro profile and matching
kernel/AppArmor version first. Do not add user namespace permission to a
general shell, interpreter, writable binary, or arbitrary launcher. Do not
disable AppArmor or change a global user namespace setting. Qualify any
future policy change with the same isolation probe and an explicit rollback
plan before enabling actual jobs.

This version contains no profile, package installation, privileged command,
automatic policy change, worker registration, or apply mode. Policy
changes require a separate reviewed deployment and user approval.

Official Ubuntu documentation:
- [Ubuntu 24.04 release notes](https://documentation.ubuntu.com/release-notes/24.04/)
- [AppArmor security documentation](https://documentation.ubuntu.com/security/security-features/privilege-restriction/apparmor/)
- [Ubuntu 25.04 release notes (Bubblewrap profile)](https://documentation.ubuntu.com/release-notes/25.04/)

## CI evidence

The ubuntu-latest job (currently Ubuntu 26.04) requires a real successful sandbox probe with the current distro Bubblewrap. Ubuntu 22.04’s older Bubblewrap lacks the required sized-tmpfs option; the probe does not remove that limit. Ubuntu 24.04
also runs the actual binary and checks the result. It may report a real
kernel namespace/loopback denial, in which case the diagnostic test passes
only if the command returns exit 1 and `ready:false`. That is evidence of
safe refusal, not of working shell isolation on Ubuntu 24.04. Any other
failure, or a denial in the positive job, fails CI. No test or security
control is skipped. Bubblewrap retains PWD even with --clearenv; the runner pins it to /work and the probe rejects any other value or unexpected environment keys.
