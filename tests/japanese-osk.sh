#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
node --test tests/osk-focus.mjs
grep -Fxq 'DefaultIM=mozc' devices/surface-go2/pending/japanese-osk/profile
grep -Fxq '1=Hiragana_Katakana' devices/surface-go2/pending/japanese-osk/config
if grep -Fq -- '--auto' devices/surface-go2/pending/japanese-osk/90-faceboard-deskintl.conf; then exit 1; fi
