#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source devices/surface-go2/pending/restore-boot-session
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
runtime_dir() { echo "$tmp"; }
id() { echo 1000; }
stat() { echo 1000; }
uptime_seconds() { echo "${UPTIME:-10}"; }
sleep() { UPTIME="${FINAL_UPTIME:-35}"; PHASE=final; }
loginctl() {
  case "$1" in
    list-sessions) printf 'c1 1000 user seat0\nc2 125 gdm seat0\n';;
    show-seat) echo "${ACTIVE:-c2}";;
    activate) printf '%s\n' "$2" > "$tmp/activated";;
    show-session)
      case "$2:${3#--property=}" in
        c1:User) echo "${OWNER:-1000}";;
        c1:Service) echo "${SERVICE:-gdm-autologin}";;
        c1:Seat|c2:Seat) echo seat0;;
        c1:Remote) echo "${REMOTE:-no}";;
        c1:LockedHint) if [[ ${PHASE:-initial} == final ]]; then echo "${FINAL_LOCK:-no}"; else echo "${LOCK:-no}"; fi;;
        c1:Class) echo user;;
        c2:User) echo 125;;
        c2:Class) echo "${GREETER_CLASS:-greeter}";;
        c2:Service) echo "${GREETER_SERVICE:-gdm-launch-environment}";;
        *) echo unknown;;
      esac;;
    *) return 1;;
  esac
}
reset() { rm -rf "$tmp/faceboard-boot-session-restored" "$tmp/activated"; }
check_no() { reset; (restore); test ! -e "$tmp/activated"; }
reset; (restore); test "$(cat "$tmp/activated")" = c1
rm "$tmp/activated"; (restore); test ! -e "$tmp/activated"
UPTIME=90 check_no
FINAL_UPTIME=120 check_no
OWNER=1001 check_no
SERVICE=gdm-password check_no
REMOTE=yes check_no
LOCK=yes check_no
FINAL_LOCK=yes check_no
ACTIVE=c1 check_no
GREETER_CLASS=user check_no
GREETER_SERVICE=gdm-password check_no
echo 'Boot session guards passed'
