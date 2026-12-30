#!/usr/bin/env bash
# Compile the exact touch-keyboard source without installing or launching it.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
patches=$root/devices/surface-go2/pending/japanese-osk
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git clone --depth 1 --branch v0.20 https://github.com/jjsullivan5196/wvkbd.git "$tmp/wvkbd"
cd "$tmp/wvkbd"
test "$(git rev-parse HEAD)" = 6b41504a0cb58fd1163fa44692398fbd61f8905f
git apply --check "$patches/deskintl.patch"
git apply "$patches/deskintl.patch"
git apply --check "$patches/programming.patch"
git apply "$patches/programming.patch"
make -j2 LAYOUT=deskintl wvkbd-deskintl
layers=$(./wvkbd-deskintl --list-layers)
for layer in full code special; do grep -Fxq "$layer" <<<"$layers"; done
echo 'Pinned programming keyboard build passed'
