# Bubblewrap/AppArmor policy audit and disposable CI trial

This is a read-only audit, not permission to alter a real device.
Run the fixed audit executable unprivileged:

```sh
faceboard-setup dev-shell policy-audit
# Or, from the reviewed source checkout:
/usr/bin/python3 -I -B common/dev-shell/policy_audit.py
```

The JSON reports only fixed binary/profile metadata (owner/mode, setuid
bit, bounded SHA-256), file-capability presence, installed package
versions, kernel restriction indicators, exact known loaded profile
modes, and whether the installed profile equals the packaged extra
profile. Permission-denied readings are unknown, not false assurance.
The audit does not load, replace, disable or remove any policy; it does
not modify sysctl values, query private users, transmit data, or read
unrelated config. Local override paths are fixed and only metadata/hash
is returned. A hash comparison alone cannot prove loaded policy or
meaningful isolation.

## Official distro source

Ubuntu 24.04 LTS (Noble) introduces restricted unprivileged user
namespace use. The Noble updates package list shows the stock extra
profile at `/usr/share/apparmor/extra-profiles/bwrap-userns-restrict`
from `apparmor-profiles`; do not assume it is active.

- [Ubuntu Noble package file list](https://packages.ubuntu.com/noble-updates/all/apparmor-profiles/filelist)
- [Noble AppArmor package version](https://packages.ubuntu.com/noble-updates/apparmor)
- [Noble Bubblewrap package version](https://packages.ubuntu.com/noble-updates/bubblewrap)
- [Upstream AppArmor 4.0.1 exact profile source](https://gitlab.com/apparmor/apparmor/-/raw/v4.0.1/profiles/apparmor/profiles/extras/bwrap-userns-restrict)
- [Ubuntu Noble apparmor_parser manual](https://manpages.ubuntu.com/manpages/noble/man8/apparmor_parser.8.html)
- [Ubuntu Noble Bubblewrap manual](https://manpages.ubuntu.com/manpages/noble/man1/bwrap.1.html)

The upstream profile attaches to the fixed `/usr/bin/bwrap` executable,
permits namespace setup, and transitions the payload into stacked
`unpriv_bwrap` restrictions denying capabilities. It is not restricted to
one user or Faceboard, and that child profile itself still permits
user-namespace creation. For the proposed future shell sandbox, require
explicit `--unshare-user --disable-userns --assert-userns-disabled`
in addition to the reviewed existing isolation flags. Noble's manual
documents the private namespace mechanism for denying further user
namespaces; this is not a global kernel sysctl change. A real-device
policy installation is a separate operator decision after checking
actual installed package bytes/versions, root ownership, local overrides
and loaded profile state. Never install a custom broad unconfined
profile or disable system-wide AppArmor restrictions.

## CI-only trial

The separate workflow runs on a disposable GitHub-hosted Ubuntu 24.04
runner. It installs official signed-archive packages, checks fixed
package ownership/verification and stock/root-owned files, records the
global restriction state and hash, and refuses local overrides or
conflicting loaded profiles. It compiles the exact stock profile without
loading, checks the exact two profile names, and uses parser **add-only**
only when neither profile is present and no installed policy file
exists. It never replaces an existing profile or creates a system
policy file. An existing enforced pair may be tested read-only only
when the installed file matches the packaged bytes.

The strict test checks actual user/PID/network namespace identity,
isolated HOME and loopback only, read-only root/usr, exact enforced
payload stack, zero effective/permitted/ambient capabilities,
NoNewPrivs=1 and rejection of a fixed nested user-namespace attempt
after confirming isolation. It removes only the newly loaded stock
profile definitions by the same source on exit, checks the restriction
state/hash is unchanged, and fails closed if a prerequisite or
verification is unavailable. If the runner has unrestricted user
namespaces, success establishes the stock-profile/strict-path test on
that environment but not reproduction of a restricted device. The
workflow reports that distinction. If the distro profile cannot be
loaded or the sandbox remains blocked, CI fails; no fallback policy.

The privileged CI test lives under `.github/ci/` and is not included
in the shipped npm package or normal CLI. It requires GitHub-hosted
Ubuntu 24.04 CI guards and explicit workflow opt-in. Never execute it
on ze, Surface, or a self-hosted real machine.
