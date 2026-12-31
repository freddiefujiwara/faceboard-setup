#!/usr/bin/env bash
set -euo pipefail
umask 077
root="$(cd -- "$(dirname -- "$0")"/.. && pwd)"
mode="${1:---dry-run}"
[[ "$#" -le 1 && ( "$mode" == --dry-run || "$mode" == --apply ) ]] || exit 2
echo 'Install optional v2 local README development worker and client. No service is started; no credentials or configuration are read or created.'
[[ "$mode" == --apply ]] || exit 0
[[ $(id -u) != 0 ]] || exit 2

# Install under the invoking user's absolute directory only. Existing private
# bundles and command wrappers must match exactly; never update user code in place.
[[ "${HOME:-}" == /* && -d "$HOME" && ! -L "$HOME" && -O "$HOME" && "$(realpath -e -- "$HOME")" == "$HOME" ]] || exit 2
bin="$HOME/.local/bin"
share="$HOME/.local/share"
dest="$share/faceboard-dev-local-v2"
commands=(faceboard-dev-local-worker-v2 faceboard-dev-local-job-v2)
files=(
  dev-local-v2/local_worker.py
  dev-local-v2/faceboard-dev-local-job
  dev-jobs/worker.py
  dev-trial/trial.py
  dev-trial/run_trial.py
  dev-trial/publish_trial.py
  dev-model/model_loop.py
  dev-model/pr_contract.py
  dev-github/broker.py
)
for f in "${files[@]}"; do
  source_dir="$root/$(dirname "$f")"
  source_file="$root/$f"
  [[ -d "$source_dir" && ! -L "$source_dir" && -f "$source_file" && ! -L "$source_file" ]] || exit 2
  for src in "$source_dir" "$source_file"; do
    src_owner=$(stat -c %u -- "$src")
    src_mode=$(stat -c %a -- "$src")
    [[ ( "$src_owner" == 0 || "$src_owner" == "$(id -u)" ) && $((8#$src_mode & 0022)) == 0 ]] || exit 2
  done
done
# Refuse symlinks or unsafe preexisting parent directories.
safe_directory() {
  [[ -d "$1" && ! -L "$1" && -O "$1" ]] || return 1
  local permissions
  permissions=$(stat -c %a -- "$1")
  [[ $((8#$permissions & 0022)) == 0 ]]
}
safe_directory "$HOME" || exit 2
for p in "$HOME/.local" "$bin" "$share"; do
  [[ ! -L "$p" ]] || exit 2
  if [[ -e "$p" ]]; then safe_directory "$p" || exit 2; fi
done
[[ ! -L "$dest" ]] || exit 2
for name in "${commands[@]}"; do
  [[ ! -L "$bin/$name" ]] || exit 2
done
mkdir -p -- "$bin" "$share"
stage=$(mktemp -d "$share/.dev-local-stage-XXXXXXXX")
stagebin=$(mktemp -d "$bin/.dev-local-stage-XXXXXXXX")
trap 'rm -rf -- "$stage" "$stagebin"' EXIT
for f in "${files[@]}"; do
  mkdir -p -- "$stage/$(dirname "$f")"
  install -m 0600 -- "$root/$f" "$stage/$f"
done
# Both wrappers run reviewed installed source via isolated Python. No ambient
# module search, npm checkout path, credential handling or service activation.
for name in "${commands[@]}"; do
  script=local_worker.py
  [[ "$name" != faceboard-dev-local-job-v2 ]] || script=faceboard-dev-local-job
  {
    echo '#!/bin/bash'
    echo 'set -euo pipefail'
    printf 'entry=%q\n' "$dest/dev-local-v2/$script"
    echo 'exec /usr/bin/python3 -I -B "$entry" "$@"'
  } > "$stagebin/$name"
  chmod 0700 "$stagebin/$name"
done
check_bundle() {
  [[ -d "$dest" && ! -L "$dest" && -O "$dest" && "$(stat -c %a -- "$dest")" == 700 ]] || return 1
  diff -qr --no-dereference "$stage" "$dest" >/dev/null || return 1
  for f in "${files[@]}"; do
    [[ -d "$dest/$(dirname "$f")" && ! -L "$dest/$(dirname "$f")" && -O "$dest/$(dirname "$f")" && "$(stat -c %a -- "$dest/$(dirname "$f")")" == 700 ]] || return 1
    [[ -f "$dest/$f" && ! -L "$dest/$f" && -O "$dest/$f" && "$(stat -c %a -- "$dest/$f")" == 600 && "$(stat -c %h -- "$dest/$f")" == 1 ]] || return 1
  done
}
check_command() {
  local name=$1
  [[ -f "$bin/$name" && ! -L "$bin/$name" && -O "$bin/$name" && "$(stat -c %a -- "$bin/$name")" == 700 && "$(stat -c %h -- "$bin/$name")" == 1 ]] &&
    cmp -s -- "$stagebin/$name" "$bin/$name"
}
if [[ -e "$dest" ]]; then check_bundle || exit 2; fi
for name in "${commands[@]}"; do
  if [[ -e "$bin/$name" ]]; then check_command "$name" || exit 2; fi
done
# Publish stage atomically; -n refuses a destination created concurrently.
if [[ ! -e "$dest" ]]; then
  mv -nT -- "$stage" "$dest"
  if [[ -e "$stage" ]]; then check_bundle || exit 2; fi
fi
for name in "${commands[@]}"; do
  if [[ ! -e "$bin/$name" ]]; then
    mv -nT -- "$stagebin/$name" "$bin/$name"
  fi
  if [[ -e "$stagebin/$name" ]]; then check_command "$name" || exit 2; fi
done
