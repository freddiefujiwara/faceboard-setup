# Synthetic development pipeline

The fixture connects the bounded synthetic Gemini tool-call loop, actual
isolated Git runner and approval-bound PR proposal. Tests use synthetic
model responses and real bubblewrap / Git. The private bundle contains
only generated fixture history and can be inspected by a trusted broker.
After an exact digest approval, the fixture publisher independently
re-verifies base, commit, parent, paths, README contents and checks; then
pushes the exact branch to a newly generated local bare Git repository and
verifies main is unchanged. It never publishes to GitHub, creates a real PR
or returns a fake PR URL.

A future real GitHub writer must obtain a narrowly scoped credential outside
the sandbox, verify a separately authorized repository/branch and current
remote base, push only the approved commit to a non-main branch without
force, then create or lookup the exact PR and verify the URL. No writer or
automatic credential access is wired here.
