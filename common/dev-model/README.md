# Synthetic model tool loop and PR proposal contract

This module is a separate experiment. It has no automatic service or
live-call entrypoint. The fixed fixture task allows only a synthetic
README read, exact approved replacement, independent check and finish.
The bounded loop follows the Gemini GenerateContent function-call
protocol and preserves opaque model response parts (including thought
signatures) unchanged. A trusted model broker would call the fixed Google
HTTPS endpoint with a separate operator-provided API key. The runner
or model tools never receive that key. Redirects are refused, requests
and responses are bounded, model calls are capped, and errors are generic.
Tests inject synthetic model responses and a fake HTTP opener. No actual
API usage, charges, personal code, keys or external write is tested.

The PR proposal is read-only. The trusted broker must independently
verify the exact registered repository, base SHA, commit SHA, approved
README-only diff and successful tests. A digest binds review approval
to the exact proposal. No merge, release, deployment, broad credential
access or arbitrary API call is offered. No actual GitHub writer/token
exists here. A future broker and real test repository require explicit
operator authorization and an isolated, narrowly scoped credential.

References: https://ai.google.dev/gemini-api/docs/function-calling
and https://ai.google.dev/api/generate-content.
