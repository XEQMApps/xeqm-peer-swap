#!/usr/bin/env bash
# Undo what init.sh set up, to practise a fresh install.
#
#   1. Stops BasicSwap (and its coin daemons) for the data directory.
#   2. Moves the data directory aside to <datadir>.backup-<date>, keeping wallets.
#      With --delete-data it is deleted instead (asks you to type DELETE).
#   3. Removes the Python environment (.venv).
#   4. Removes the OS packages init.sh installed (listed in .bsx-system-packages).
#      Packages that were already on the system are never touched.
#
# Usage: ./clean.sh [options]
#   --datadir=DIR     Data directory (default: $BSX_DATADIR or ~/.basicswap)
#   --venv=DIR        Python environment (default: <repo>/.venv)
#   --delete-data     Permanently delete the data directory instead of backing it up
#   --keep-data       Leave the data directory alone
#   --keep-venv       Leave the Python environment alone
#   --keep-packages   Leave OS packages alone
#   --clear-pip-cache Also empty pip's download cache, so init.sh re-downloads every
#                     Python package like on a new machine (shared with other projects)
#   -y, --yes         Don't ask for confirmation (--delete-data still asks)
#   -h, --help        Show this help

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATADIR="${BSX_DATADIR:-$HOME/.basicswap}"
VENV="${BSX_VENV:-$REPO_DIR/.venv}"
PKG_MANIFEST="$REPO_DIR/.bsx-system-packages"
DATA_MODE=backup   # backup | delete | keep
DO_VENV=1
DO_PACKAGES=1
CLEAR_PIP_CACHE=0
ASSUME_YES=0

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mWarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }
usage() { sed -n '2,22p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

for arg in "$@"; do
  case "$arg" in
    --datadir=*) DATADIR="${arg#*=}" ;;
    --venv=*) VENV="${arg#*=}" ;;
    --delete-data) DATA_MODE=delete ;;
    --keep-data) DATA_MODE=keep ;;
    --keep-venv) DO_VENV=0 ;;
    --keep-packages) DO_PACKAGES=0 ;;
    --clear-pip-cache) CLEAR_PIP_CACHE=1 ;;
    -y|--yes) ASSUME_YES=1 ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown option: $arg (see --help)" ;;
  esac
done
DATADIR="${DATADIR/#\~/$HOME}"
VENV="${VENV/#\~/$HOME}"

[ "$(id -u)" -ne 0 ] || die "Don't run this as root; run it as the user that ran init.sh."

# ---------------------------------------------------------------- safety checks
DATADIR="$(realpath -m "$DATADIR")"
VENV="$(realpath -m "$VENV")"
case "$DATADIR" in
  /|/home|/root|/usr|/etc|/var|/tmp|"$HOME"|"$REPO_DIR") die "Refusing to touch data directory $DATADIR" ;;
esac
if [ "$DATA_MODE" != keep ] && [ -e "$DATADIR" ] && [ ! -f "$DATADIR/basicswap.json" ] && [ ! -d "$DATADIR/particl" ]; then
  die "$DATADIR doesn't look like a BasicSwap data directory; not touching it."
fi
if [ "$DO_VENV" -eq 1 ] && [ -e "$VENV" ] && [ ! -f "$VENV/pyvenv.cfg" ]; then
  die "$VENV doesn't look like a Python virtualenv; not touching it."
fi

ask() {  # question -> 0 if yes
  [ "$ASSUME_YES" -eq 1 ] && return 0
  [ -t 0 ] || die "Not running in a terminal; pass --yes to confirm."
  local reply
  read -r -p "$1 [y/N] " reply
  [[ "$reply" =~ ^[Yy]([Ee][Ss])?$ ]]
}

# ---------------------------------------------------------------- plan
backup_dir="$DATADIR.backup-$(date +%Y%m%d-%H%M%S)"
pkgs=()
pm=""
if [ "$DO_PACKAGES" -eq 1 ] && [ -f "$PKG_MANIFEST" ]; then
  while read -r m p; do
    [ -n "${p:-}" ] || continue
    pm="$m"; pkgs+=("$p")
  done < "$PKG_MANIFEST"
fi

echo
say "This will reset BasicSwap so you can install it fresh:"
echo "  - Stop BasicSwap and its coin daemons using $DATADIR"
case "$DATA_MODE" in
  backup) [ -e "$DATADIR" ] && echo "  - Move $DATADIR to $backup_dir (wallets kept)" || echo "  - Data directory $DATADIR: not present" ;;
  delete) [ -e "$DATADIR" ] && echo "  - PERMANENTLY DELETE $DATADIR, including all wallets" || echo "  - Data directory $DATADIR: not present" ;;
  keep)   echo "  - Keep $DATADIR" ;;
esac
if [ "$DO_VENV" -eq 1 ]; then
  [ -e "$VENV" ] && echo "  - Remove the Python environment $VENV" || echo "  - Python environment $VENV: not present"
fi
if [ "$DO_PACKAGES" -eq 1 ]; then
  if [ ${#pkgs[@]} -gt 0 ]; then
    echo "  - Remove OS packages installed by init.sh ($pm): ${pkgs[*]}"
  else
    echo "  - OS packages: none were installed by init.sh, nothing to remove"
  fi
fi
PIP_CACHE="${PIP_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/pip}"
if [ "$CLEAR_PIP_CACHE" -eq 1 ]; then
  [ -d "$PIP_CACHE" ] && echo "  - Empty pip's download cache $PIP_CACHE ($(du -sh "$PIP_CACHE" 2>/dev/null | cut -f1))" || echo "  - pip cache: empty"
fi
echo
ask "Continue?" || { echo "Cancelled."; exit 1; }

if [ "$DATA_MODE" = delete ] && [ -e "$DATADIR" ]; then
  [ -t 0 ] || die "Deleting the data directory needs a terminal to confirm."
  warn "Deleting $DATADIR destroys every wallet in it. Without your recovery phrase the funds are gone for good."
  read -r -p "Type DELETE to confirm: " reply
  [ "$reply" = "DELETE" ] || { echo "Cancelled."; exit 1; }
fi

# ---------------------------------------------------------------- stop processes
self=$$
pids_matching() {  # substring match on each command line; a trailing space in $1 means "end of argument"
  ps -eo pid=,args= | while read -r pid args; do
    [ "$pid" = "$self" ] && continue
    case "$args" in *clean.sh*) continue ;; esac  # this script and its subshells
    case "$args " in
      *"$1"*) echo "$pid" ;;
    esac
  done
}

stop_pids() {  # signal seconds pids...
  local sig="$1" secs="$2"; shift 2
  [ $# -gt 0 ] || return 0
  kill "-$sig" "$@" 2>/dev/null || true
  for _ in $(seq 1 "$secs"); do
    local alive=0 p
    for p in "$@"; do kill -0 "$p" 2>/dev/null && alive=1; done
    [ "$alive" -eq 0 ] && return 0
    sleep 1
  done
  return 1
}

run_pids=()
setup_pids=()
for pid in $(pids_matching "--datadir=$DATADIR "); do
  args="$(ps -o args= -p "$pid" 2>/dev/null || true)"
  case "$args" in
    *basicswap.bin.run*|*basicswap-run*) run_pids+=("$pid") ;;
    *basicswap.bin.first_run*|*basicswap.bin.prepare*|*coin_manager_job*) setup_pids+=("$pid") ;;
  esac
done
if [ ${#run_pids[@]} -gt 0 ]; then
  say "Stopping BasicSwap (pid ${run_pids[*]})…"
  stop_pids INT 120 "${run_pids[@]}" || { warn "BasicSwap didn't stop in time, forcing."; stop_pids KILL 10 "${run_pids[@]}" || true; }
fi
if [ ${#setup_pids[@]} -gt 0 ]; then
  say "Stopping setup/helper processes (pid ${setup_pids[*]})…"
  stop_pids TERM 30 "${setup_pids[@]}" || stop_pids KILL 10 "${setup_pids[@]}" || true
fi
# Coin daemons and gpg-agent started for this data dir.
left=()
while read -r pid; do [ -n "$pid" ] && left+=("$pid"); done < <(pids_matching "$DATADIR/")
if [ ${#left[@]} -gt 0 ]; then
  say "Stopping leftover processes using $DATADIR (pid ${left[*]})…"
  stop_pids TERM 60 "${left[@]}" || stop_pids KILL 10 "${left[@]}" || true
fi

# ---------------------------------------------------------------- data directory
if [ -e "$DATADIR" ]; then
  case "$DATA_MODE" in
    backup) mv "$DATADIR" "$backup_dir"; say "Data directory moved to $backup_dir" ;;
    delete) rm -rf "$DATADIR"; say "Data directory deleted." ;;
    keep)   say "Data directory kept." ;;
  esac
fi

# ---------------------------------------------------------------- python env
if [ "$DO_VENV" -eq 1 ] && [ -e "$VENV" ]; then
  rm -rf "$VENV"
  say "Python environment removed."
fi

if [ "$CLEAR_PIP_CACHE" -eq 1 ] && [ -d "$PIP_CACHE" ]; then
  case "$(basename "$PIP_CACHE")" in
    pip) rm -rf "$PIP_CACHE"; say "pip cache emptied." ;;
    *) warn "Not clearing $PIP_CACHE (unexpected path)." ;;
  esac
fi

# ---------------------------------------------------------------- os packages
if [ "$DO_PACKAGES" -eq 1 ] && [ ${#pkgs[@]} -gt 0 ]; then
  sudo=""
  command -v sudo >/dev/null 2>&1 && sudo="sudo"
  say "Removing OS packages installed by init.sh (you may be asked for your password)…"
  rc=0
  case "$pm" in
    apt)    $sudo apt-get remove -y "${pkgs[@]}" || rc=$? ;;
    dnf)    $sudo dnf remove -y "${pkgs[@]}" || rc=$? ;;
    pacman) $sudo pacman -R --noconfirm "${pkgs[@]}" || rc=$? ;;
    zypper) $sudo zypper --non-interactive remove "${pkgs[@]}" || rc=$? ;;
    *) warn "Unknown package manager '$pm' in $PKG_MANIFEST"; rc=1 ;;
  esac
  if [ "$rc" -eq 0 ]; then
    rm -f "$PKG_MANIFEST"
    say "OS packages removed."
  else
    warn "Package removal failed (exit $rc). Run ./clean.sh from a terminal, or remove them yourself: ${pkgs[*]}"
  fi
fi

echo
say "Done. Run ./init.sh to install BasicSwap from scratch."
