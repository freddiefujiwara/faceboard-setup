#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd)"
mode="${1:---dry-run}"
[[ "$mode" == --dry-run || "$mode" == --apply ]] || exit 2
echo 'Install the optional fixture development worker and fixed local client. No service is started.'
[[ "$mode" == --apply ]] || exit 0
[[ $(id -u) != 0 ]] || exit 2
bin="$HOME/.local/bin"
[[ ! -L "$HOME/.local" && ! -L "$bin" ]] || exit 2
for pair in 'faceboard-dev-job:faceboard-dev-job' 'worker.py:faceboard-dev-job-worker'; do
 src="${pair%:*}"; name="${pair#*:}"; dest="$bin/$name"
 [[ ! -L "$dest" ]] || exit 2
 if [[ -e "$dest" ]]; then [[ -f "$dest" && -O "$dest" ]] && cmp -s "$root/$src" "$dest" || exit 2; fi
done
mkdir -p "$bin"
stage=$(mktemp -d "$bin/.dev-job-stage-XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
install -m 0755 "$root/faceboard-dev-job" "$stage/faceboard-dev-job"
install -m 0755 "$root/worker.py" "$stage/faceboard-dev-job-worker"
for name in faceboard-dev-job-worker faceboard-dev-job; do
 [[ -e "$bin/$name" ]] || mv "$stage/$name" "$bin/$name"
done
