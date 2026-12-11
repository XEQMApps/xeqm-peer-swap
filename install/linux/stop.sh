#!/usr/bin/env bash
# Stop PeerSwap and everything it runs: the app (cleanly, like Ctrl+C), its
# coin daemons and wallet RPCs, its private Tor instance and its gpg-agent.
# Start it again with ./install/linux/init.sh.
#
# Usage: ./install/linux/stop.sh [options]
#   --datadir=DIR     Data directory (default: $BSX_DATADIR or ~/.basicswap)
#   --timeout=SECS    How long to wait for a clean shutdown (default: 180)
#   --keep-tor        Leave PeerSwap's Tor instance running
#   -h, --help        Show this help
#
# It never force-kills PeerSwap or a coin daemon: if the shutdown takes longer
# than --timeout, it stops and tells you, so wallets are never cut off mid-write.
# A system Tor service (port 9050) is never touched.

set -euo pipefail

DATADIR="${BSX_DATADIR:-$HOME/.basicswap}"
TIMEOUT=180
STOP_TOR=1

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mWarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

usage() { sed -n '2,15p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

for arg in "$@"; do
  case "$arg" in
    --datadir=*) DATADIR="${arg#*=}" ;;
    --timeout=*) TIMEOUT="${arg#*=}" ;;
    --keep-tor) STOP_TOR=0 ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown option: $arg (see --help)" ;;
  esac
done
DATADIR="${DATADIR/#\~/$HOME}"
DATADIR="${DATADIR%/}"
case "$TIMEOUT" in ''|*[!0-9]*) die "--timeout must be a number of seconds." ;; esac
[ "$(id -u)" -ne 0 ] || die "Don't run this as root; run it as the user that owns the wallets."
[ -f "$DATADIR/basicswap.json" ] || die "No PeerSwap install found in $DATADIR."

self=$$
pids_matching() {  # pids whose command line contains $1 (trailing space = end of argument)
  ps -eo pid=,args= | while read -r pid args; do
    [ "$pid" = "$self" ] && continue
    case "$args" in *stop.sh*) continue ;; esac  # this script and its subshells
    case "$args " in *"$1"*) echo "$pid" ;; esac
  done
}
alive() { local p; for p in "$@"; do kill -0 "$p" 2>/dev/null && return 0; done; return 1; }
wait_gone() {  # seconds pids...: 0 once all have exited, 1 on timeout
  local secs="$1" waited=0; shift
  while alive "$@"; do
    [ "$waited" -ge "$secs" ] && return 1
    sleep 1; waited=$((waited + 1))
  done
}

# ---------------------------------------------------------------- PeerSwap
run_pids=(); job_pids=(); setup_pids=()
for pid in $(pids_matching "--datadir=$DATADIR "); do
  args="$(ps -o args= -p "$pid" 2>/dev/null || true)"
  case "$args" in
    *basicswap.bin.run*|*basicswap-run*) run_pids+=("$pid") ;;
    *coin_manager_job*|*basicswap.bin.prepare*|*basicswap-prepare*) job_pids+=("$pid") ;;
    *basicswap.bin.first_run*) setup_pids+=("$pid") ;;
  esac
done

# Interrupting these could leave a half-installed coin or wallet.
if [ ${#job_pids[@]} -gt 0 ]; then
  die "Setup, an update or a Coin Manager job is in progress (pid ${job_pids[*]}). Let it finish, then run ./install/linux/stop.sh again; see Settings -> Coin Manager or $DATADIR/coin_manager.log."
fi

# The first-run setup page only waits for input until prepare starts (caught above).
if [ ${#setup_pids[@]} -gt 0 ]; then
  say "Stopping the setup page (pid ${setup_pids[*]})…"
  kill -TERM "${setup_pids[@]}" 2>/dev/null || true
  wait_gone 30 "${setup_pids[@]}" || warn "The setup page (pid ${setup_pids[*]}) is still running."
fi

if [ ${#run_pids[@]} -eq 0 ]; then
  say "PeerSwap isn't running."
else
  say "Stopping PeerSwap (pid ${run_pids[*]})… this can take a minute while coin daemons shut down."
  kill -INT "${run_pids[@]}" 2>/dev/null || true
  wait_gone "$TIMEOUT" "${run_pids[@]}" \
    || die "PeerSwap is still shutting down after ${TIMEOUT}s. Wait and run ./install/linux/stop.sh again, or use --timeout=SECS. It was not force-killed."
  say "PeerSwap stopped."
fi

# ---------------------------------------------------------------- coin daemons
# Coin daemons and wallet RPCs run with paths inside the data dir. PeerSwap
# stops the ones it started; wait for any stragglers, and stop leftovers whose
# PeerSwap is already gone (TERM is their own clean shutdown).
daemon_pids() {
  local pid exe
  while read -r pid; do
    [ -n "$pid" ] || continue
    exe="$(ps -o args= -p "$pid" 2>/dev/null | awk '{print $1}')"
    case "${exe##*/}" in  # handled below, or viewers that only have a file open
      ''|tor|gpg-agent|dirmngr|keyboxd|scdaemon|tail|less|more|cat|grep|vi|vim|nano|code) continue ;;
    esac
    echo "$pid"
  done < <(pids_matching "$DATADIR/")
}

grace=0  # PeerSwap stops its own daemons; give it time only if it was running
[ ${#run_pids[@]} -eq 0 ] || grace=30
left=($(daemon_pids))
if [ ${#left[@]} -gt 0 ]; then
  [ "$grace" -eq 0 ] || say "Waiting for coin daemons to exit…"
  if ! wait_gone "$grace" "${left[@]}"; then
    left=($(daemon_pids))
    say "Stopping coin daemons still running: $(ps -o comm= -p "${left[@]}" | tr '\n' ' ')"
    kill -TERM "${left[@]}" 2>/dev/null || true
    if ! wait_gone "$TIMEOUT" "${left[@]}"; then
      left=($(daemon_pids))
      warn "Still running from $DATADIR (pid ${left[*]}): $(ps -o comm= -p "${left[@]}" | tr '\n' ' ')"
      die "These were not force-killed. Wait and run ./install/linux/stop.sh again."
    fi
  fi
  say "Coin daemons stopped."
fi

# ---------------------------------------------------------------- Tor
# Only this install's private instance: its pid file, checked against its torrc.
tor_pid=""
if [ -f "$DATADIR/tor/tor.pid" ]; then
  p="$(tr -dc '0-9' < "$DATADIR/tor/tor.pid")"
  if [ -n "$p" ] && kill -0 "$p" 2>/dev/null \
     && tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null | grep -qF "$DATADIR/tor/torrc"; then
    tor_pid="$p"
  fi
fi
if [ -z "$tor_pid" ]; then
  :
elif [ "$STOP_TOR" -eq 0 ]; then
  say "Leaving PeerSwap's Tor running (pid $tor_pid)."
else
  say "Stopping PeerSwap's Tor (pid $tor_pid)…"
  kill -TERM "$tor_pid" 2>/dev/null || true
  wait_gone 30 "$tor_pid" && say "Tor stopped." || warn "Tor (pid $tor_pid) is still shutting down."
fi

# ---------------------------------------------------------------- gpg-agent
# prepare and the Coin Manager verify downloads with GnuPG in <datadir>/gnupg.
if [ -d "$DATADIR/gnupg" ] && [ -n "$(pids_matching "$DATADIR/gnupg")" ]; then
  if command -v gpgconf >/dev/null 2>&1; then
    say "Stopping gpg-agent for $DATADIR/gnupg…"
    gpgconf --homedir "$DATADIR/gnupg" --kill all 2>/dev/null || warn "gpgconf couldn't stop gpg-agent."
  else
    warn "gpg-agent is running for $DATADIR/gnupg, but gpgconf isn't installed to stop it."
  fi
fi

say "All stopped. Start PeerSwap again with ./install/linux/init.sh"
