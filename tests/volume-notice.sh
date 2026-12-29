#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export CAPTURE="$tmp/capture"
cat > "$tmp/wpctl" <<'MOCK'
#!/usr/bin/env bash
[[ "$1 $2" == 'get-volume @DEFAULT_AUDIO_SINK@' ]] || exit 3
[[ "${WPCTL_ERROR:-0}" == 0 ]] || exit 1
if [[ "${WPCTL_HANG:-0}" == 1 ]]; then sleep 10; fi
printf '%s\n' "$VOLUME"
MOCK
cat > "$tmp/curl" <<'MOCK'
#!/usr/bin/env bash
printf '%s\n' "$@" > "$CAPTURE"
exit "${CURL_ERROR:-0}"
MOCK
chmod +x "$tmp/wpctl" "$tmp/curl"
export PATH="$tmp:$PATH"
run() { rm -f "$CAPTURE"; common/pending/faceboard-volume-notice; }
check() {
  VOLUME="$1" run
  grep -Fxq -- "$2" "$CAPTURE"
  grep -Fxq 'X-Faceboard: 1' "$CAPTURE"
  grep -Fxq 'Content-Type: application/json' "$CAPTURE"
  grep -Fxq 'POST' "$CAPTURE"
  grep -Fxq -- '--max-time' "$CAPTURE"
  grep -Fxq 'http://127.0.0.1:2525/notice' "$CAPTURE"
}
check 'Volume: 0.00' '{"text":"音量 0%"}'
check 'Volume: 0.85' '{"text":"音量 85%"}'
check 'Volume: 0.846' '{"text":"音量 85%"}'
check 'Volume: 1.00' '{"text":"音量 100%"}'
check 'Volume: 1.05' '{"text":"音量 105%"}'
check 'Volume: 1.50' '{"text":"音量 150%"}'
check 'Volume: 2.00' '{"text":"音量 200%"}'
check 'Volume: 2.90' '{"text":"音量 200%"}'
check 'Volume: 0.85 [MUTED]' '{"text":"消音"}'
VOLUME='unavailable' run; test ! -e "$CAPTURE"
VOLUME='Volume: 0.85' WPCTL_ERROR=1 run; test ! -e "$CAPTURE"
VOLUME='Volume: 0.85' WPCTL_HANG=1 run; test ! -e "$CAPTURE"
VOLUME='Volume: 0.85' CURL_ERROR=7 run; test -e "$CAPTURE"
echo 'Volume notice tests passed'
