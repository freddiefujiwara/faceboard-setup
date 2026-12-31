# Approved README voice start (v2)

The operator supplies exactly the same private local-readme approval, state
and model configuration as v1. This is a one-shot public README preparation
job, never a shell or automatic GitHub write.

```sh
faceboard-setup dev-local-v2 --apply
```

This creates an independent immutable `faceboard-dev-local-v2` bundle and
`faceboard-dev-local-worker-v2` / `faceboard-dev-local-job-v2` wrappers. It
does not overwrite the existing v1 installation, alter approvals, start a
service, or read a credential. Stop the existing worker before starting
v2 with the same operator-reviewed arguments. Both versions use the same
exclusive private socket and durable state; no concurrent migration.
The old v1 installation remains available for explicitly selected rollback.

For a registry package whose consumer permissions do not permit direct
installation, use the independently trusted verified launcher as before
with an explicit `--variant v2`, exact tarball integrity, and `--apply`.
Leaving out the variant still selects the original v1 installer.

The v2 helper's `discover` reports `submitApproved:true` only when the
current local worker supports the new fixed action. With an old worker,
the original discovery shape remains unchanged. `submit-approved` takes
no arguments or input; the worker derives the exact alias/task from its
trusted private approval. It cannot accept a voice-provided repository,
task, request ID or arbitrary command. The same job is returned for all
replays, including a previously accepted legacy job with a different
request ID. A failed or cancelled prior job does not silently restart.
The new job returns the same bounded status as legacy `submit`. Published
status is still available only from the previously verified operator
publication receipt; the voice action never publishes or merges.

Voice adapter should prefer the v2 helper if installed and separately
require an explicit current spoken start authorization. Merely discovering
the capability is not a user request to start work. No approval contents
are returned by discovery. Legacy explicit alias/task submission remains
unchanged for compatibility.

The same-UID trusted operator boundary is unchanged. There is no attempt
to authenticate individual speakers via this local Unix socket. Installation
and operator approval are separate from each spoken invocation's intent gate.
