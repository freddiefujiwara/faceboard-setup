#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
node --test tests/osk-focus.mjs
grep -Fxq 'DefaultIM=mozc' devices/surface-go2/pending/japanese-osk/profile
grep -Fxq '1=Hiragana_Katakana' devices/surface-go2/pending/japanese-osk/config
if grep -Fq -- '--auto' devices/surface-go2/pending/japanese-osk/90-faceboard-deskintl.conf; then exit 1; fi

# Verify the programming layout ships and the key popup is not disabled.
patch=devices/surface-go2/pending/japanese-osk/programming.patch
git apply --numstat "$patch" | grep -q 'layout.deskintl.h'
for label in Programming KEY_LEFTBRACE KEY_RIGHTBRACE KEY_F12 KEY_TAB 'Mod, Alt' 'Mod, Super' '日/英'; do grep -Fq "$label" "$patch"; done
if grep -Eq -- '--no-(feedback|popup|highlight)' devices/surface-go2/pending/japanese-osk/90-faceboard-deskintl.conf; then exit 1; fi
