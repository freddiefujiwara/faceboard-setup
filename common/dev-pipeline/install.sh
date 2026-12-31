#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")"/.. && pwd)"
mode="${1:---dry-run}"
[[ "$mode" == --dry-run || "$mode" == --apply ]] || exit 2
echo 'Install optional synthetic pipeline worker and local client. No service is started.'
[[ "$mode" == --apply ]] || exit 0
[[ $(id -u) != 0 ]] || exit 2
bin="$HOME/.local/bin"
share="$HOME/.local/share"
dest="$share/faceboard-dev-pipeline-v1"
wrapper="$bin/faceboard-dev-pipeline-worker"
client="$bin/faceboard-dev-job"
for p in "$HOME/.local" "$bin" "$share" "$dest" "$wrapper" "$client"; do
  [[ ! -L "$p" ]] || exit 2
done
mkdir -p "$bin" "$share"
stage=$(mktemp -d "$share/.dev-pipeline-stage-XXXXXXXX")
stagebin=$(mktemp -d "$bin/.dev-pipeline-stage-XXXXXXXX")
trap 'rm -rf "$stage" "$stagebin"' EXIT
files=(
  dev-jobs/worker.py
  dev-jobs/pipeline_fixture.py
  dev-model/model_loop.py
  dev-model/pr_contract.py
  dev-runner/runner.py
  dev-runner/fixture-adapter.py
  dev-pipeline/pipeline.py
)
for f in "${files[@]}"; do
  mkdir -p "$stage/$(dirname "$f")"
  perms=0644
  [[ "$f" != dev-runner/fixture-adapter.py ]] || perms=0755
  install -m "$perms" "$root/$f" "$stage/$f"
done
chmod -R go-rwx "$stage"
# Use fixed absolute installed package path, no environment paths or network.
{
  echo '#!/usr/bin/env bash'
  echo 'set -euo pipefail'
  printf 'worker=%q\n' "$dest/dev-jobs/worker.py"
  echo 'if [[ "${1:-}" == review ]]; then exec /usr/bin/python3 -I -B "$worker" "$@"; fi'
  echo 'exec /usr/bin/python3 -I -B "$worker" --pipeline-fixture "$@"'
} > "$stagebin/faceboard-dev-pipeline-worker"
chmod 0755 "$stagebin/faceboard-dev-pipeline-worker"
install -m 0755 "$root/dev-jobs/faceboard-dev-job" "$stagebin/faceboard-dev-job"
# Refuse conflicts. Existing baseline worker binary is never touched.
if [[ -e "$dest" ]]; then
  [[ -d "$dest" && -O "$dest" && "$(stat -c %a "$dest")" == 700 ]] || exit 2
  # Every expected file must be identical and no extras or symlinks allowed.
  diff -qr --no-dereference "$stage" "$dest" >/dev/null || exit 2
  for f in "${files[@]}"; do
    [[ -f "$dest/$f" && -O "$dest/$f" && ! -L "$dest/$f" && "$(stat -c %a "$dest/$f")" == "$(stat -c %a "$stage/$f")" ]] || exit 2
  done
fi
for f in faceboard-dev-pipeline-worker faceboard-dev-job; do
  if [[ -e "$bin/$f" ]]; then [[ -f "$bin/$f" && -O "$bin/$f" ]] && cmp -s "$stagebin/$f" "$bin/$f" || exit 2; fi
done
[[ -e "$dest" ]] || mv -T "$stage" "$dest"
for f in faceboard-dev-pipeline-worker faceboard-dev-job; do
  [[ -e "$bin/$f" ]] || mv "$stagebin/$f" "$bin/$f"
done
