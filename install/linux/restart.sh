#!/usr/bin/env bash
# Restart PeerSwap: stop it cleanly (like Ctrl+C), wait for it and its coin
# daemons to exit, then start it again with ./install/linux/init.sh.
#
# Usage: ./install/linux/restart.sh [options]
#   --datadir=DIR     Data directory (default: $BSX_DATADIR or ~/.basicswap)
#   --venv=DIR        Python virtualenv (default: <repo>/.venv)
#   --timeout=SECS    How long to wait for a clean shutdown (default: 180)
#   --stop            Only stop PeerSwap; don't start it again
#   --no-browser      Print the URL instead of opening a browser
#   -h, --help        Show this help
#
# It never force-kills PeerSwap: if the shutdown takes longer than --timeout,
# it stops and tells you, so wallets and daemons are never cut off mid-write.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"  # scripts live in <repo>/install/linux
DATADIR="${BSX_DATADIR:-$HOME/.basicswap}"
VENV="${BSX_VENV:-$REPO_DIR/.venv}"
TIMEOUT=180
START=1
INIT_ARGS=(--skip-system-packages)

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mWarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

usage() { sed -n '2,14p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

for arg in "$@"; do
  case "$arg" in
    --datadir=*) DATADIR="${arg#*=}" ;;
    --venv=*) VENV="${arg#*=}" ;;
    --timeout=*) TIMEOUT="${arg#*=}" ;;
    --stop) START=0 ;;
    --no-browser) INIT_ARGS+=(--no-browser) ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown option: $arg (see --help)" ;;
  esac
done
DATADIR="${DATADIR/#\~/$HOME}"
DATADIR="${DATADIR%/}"
VENV="${VENV/#\~/$HOME}"
case "$TIMEOUT" in ''|*[!0-9]*) die "--timeout must be a number of seconds." ;; esac
[ "$(id -u)" -ne 0 ] || die "Don't run this as root; run it as the user that owns the wallets."
[ -f "$DATADIR/basicswap.json" ] || die "No PeerSwap install found in $DATADIR. Run ./install/linux/init.sh first."

self=$$
pids_matching() {  # pids whose command line contains $1 (trailing space = end of argument)
  ps -eo pid=,args= | while read -r pid args; do
    [ "$pid" = "$self" ] && continue
    case "$args" in *restart.sh*) continue ;; esac
    case "$args " in *"$1"*) echo "$pid" ;; esac
  done
}
alive() { local p; for p in "$@"; do kill -0 "$p" 2>/dev/null && return 0; done; return 1; }

run_pids=(); job_pids=()
for pid in $(pids_matching "--datadir=$DATADIR "); do
  args="$(ps -o args= -p "$pid" 2>/dev/null || true)"
  case "$args" in
    *basicswap.bin.run*|*basicswap-run*) run_pids+=("$pid") ;;
    *coin_manager_job*|*basicswap.bin.prepare*|*basicswap.bin.first_run*) job_pids+=("$pid") ;;
  esac
done

if [ ${#job_pids[@]} -gt 0 ]; then
  die "Setup, an update or a Coin Manager job is in progress (pid ${job_pids[*]}). It restarts PeerSwap itself when it finishes; check Settings -> Coin Manager or $DATADIR/coin_manager.log."
fi

if [ ${#run_pids[@]} -eq 0 ]; then
  say "PeerSwap isn't running."
else
  say "Stopping PeerSwap (pid ${run_pids[*]})… this can take a minute while coin daemons shut down."
  kill -INT "${run_pids[@]}" 2>/dev/null || true
  waited=0
  while alive "${run_pids[@]}"; do
    if [ "$waited" -ge "$TIMEOUT" ]; then
      die "PeerSwap is still shutting down after ${TIMEOUT}s. Wait and run ./install/linux/restart.sh again, or use --timeout=SECS. It was not force-killed."
    fi
    sleep 2; waited=$((waited + 2))
  done
  say "PeerSwap stopped."
fi

# Coin daemons and wallet RPCs run with paths inside the data dir; wait for any
# stragglers so the new instance doesn't hit "port in use" or a locked wallet.
waited=0
while :; do
  left=()
  while read -r pid; do
    [ -n "$pid" ] || continue
    exe="$(ps -o args= -p "$pid" 2>/dev/null | awk '{print $1}')"
    case "${exe##*/}" in  # long-lived helpers and viewers that don't hold ports or wallets
      ''|tor|gpg-agent|dirmngr|keyboxd|scdaemon|tail|less|more|cat|grep|vi|vim|nano|code) continue ;;
    esac
    left+=("$pid")
  done < <(pids_matching "$DATADIR/")
  [ ${#left[@]} -eq 0 ] && break
  if [ "$waited" -ge 60 ]; then
    warn "Still running from $DATADIR (pid ${left[*]}): $(ps -o comm= -p "${left[@]}" | tr '\n' ' ')"
    die "Not starting PeerSwap while these are running. Check them, then run ./install/linux/restart.sh again."
  fi
  [ "$waited" -eq 0 ] && say "Waiting for coin daemons to exit…"
  sleep 2; waited=$((waited + 2))
done

[ "$START" -eq 1 ] || { say "Stopped. Start it again with ./install/linux/init.sh"; exit 0; }

say "Starting PeerSwap…"
exec "$SCRIPT_DIR/init.sh" --datadir="$DATADIR" --venv="$VENV" "${INIT_ARGS[@]}"
