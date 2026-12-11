#!/usr/bin/env bash
# PeerSwap installer and launcher for Linux.
#
# First run:  installs system packages and Python dependencies, then opens a
#             one-time setup page that shows your Particl recovery phrase and
#             creates a Particl-only install. Add other coins later in
#             Settings -> Coin Manager.
# Later runs: starts PeerSwap (if it isn't running) and opens it.
#
# Usage: ./install/linux/init.sh [options]
#   --datadir=DIR            Data directory (default: $BSX_DATADIR or ~/.basicswap)
#   --venv=DIR               Python virtualenv (default: <repo>/.venv)
#   --setup-port=N           Port for the one-time setup page (default: 12699)
#   --skip-system-packages   Don't check/install OS packages
#   --no-browser             Print URLs instead of opening a browser
#   --no-tor                 First setup only: don't route PeerSwap through Tor
#                            (Tor is on by default; change it later in Settings -> Tor)
#   --prepare-arg=ARG        Extra basicswap-prepare argument for first setup (repeatable)
#   -h, --help               Show this help

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"  # scripts live in <repo>/install/linux
DATADIR="${BSX_DATADIR:-$HOME/.basicswap}"
VENV="${BSX_VENV:-$REPO_DIR/.venv}"
SETUP_PORT="${BSX_SETUP_PORT:-12699}"
SKIP_SYSTEM=0
OPEN_BROWSER=1
USE_TOR=1
PREPARE_ARGS=()
MIN_PY_MINOR=11

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mWarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

usage() { sed -n '2,19p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

for arg in "$@"; do
  case "$arg" in
    --datadir=*) DATADIR="${arg#*=}" ;;
    --venv=*) VENV="${arg#*=}" ;;
    --setup-port=*) SETUP_PORT="${arg#*=}" ;;
    --skip-system-packages) SKIP_SYSTEM=1 ;;
    --no-browser) OPEN_BROWSER=0 ;;
    --no-tor) USE_TOR=0 ;;
    --prepare-arg=*) PREPARE_ARGS+=("--prepare-arg=${arg#*=}") ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown option: $arg (see --help)" ;;
  esac
done
DATADIR="${DATADIR/#\~/$HOME}"
VENV="${VENV/#\~/$HOME}"

[ "$(uname -s)" = "Linux" ] || die "init.sh supports Linux only. See doc/install.md for other systems."
[ "$(id -u)" -ne 0 ] || die "Don't run this as root. Run it as the user that will own the wallets; it asks for sudo only to install packages."

# ---------------------------------------------------------------- system packages
python_ok() {
  command -v python3 >/dev/null 2>&1 || return 1
  python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, $MIN_PY_MINOR) else 1)" 2>/dev/null
}
python_dev_ok() {
  python3 - <<'EOF' 2>/dev/null
import os, sys, sysconfig, ensurepip, venv  # noqa: F401
sys.exit(0 if os.path.exists(os.path.join(sysconfig.get_paths()["include"], "Python.h")) else 1)
EOF
}

missing_tools() {
  local t out=()
  for t in git gpg pkg-config gcc curl jq; do
    command -v "$t" >/dev/null 2>&1 || out+=("$t")
  done
  [ "$USE_TOR" -eq 0 ] || command -v tor >/dev/null 2>&1 || out+=(tor)
  python_ok || out+=("python3>=3.$MIN_PY_MINOR")
  python_ok && ! python_dev_ok && out+=("python3-venv/dev")
  echo "${out[*]:-}"
}

# Packages this script installed (not ones that were already there), so clean.sh
# can remove exactly those and never core system packages like python3.
PKG_MANIFEST="$REPO_DIR/.bsx-system-packages"

pkg_installed() {  # pm pkg
  case "$1" in
    apt)    dpkg-query -W -f='${Status}' "$2" 2>/dev/null | grep -q "install ok installed" ;;
    dnf|zypper) rpm -q "$2" >/dev/null 2>&1 ;;
    pacman) pacman -Q "$2" >/dev/null 2>&1 ;;
    *) return 1 ;;
  esac
}

install_system_packages() {
  local missing pm pkgs=() sudo="" new_pkgs=() p
  missing="$(missing_tools)"
  if [ -z "$missing" ]; then
    say "System packages: all present."
    return
  fi
  say "Missing: $missing"
  if command -v apt-get >/dev/null 2>&1; then
    pm=apt; pkgs=(git python3 python3-venv python3-dev libpython3-dev gnupg pkg-config gcc libc6-dev curl jq ca-certificates)
  elif command -v dnf >/dev/null 2>&1; then
    pm=dnf; pkgs=(git python3 python3-devel gnupg2 pkgconf-pkg-config gcc glibc-devel curl jq ca-certificates)
  elif command -v pacman >/dev/null 2>&1; then
    pm=pacman; pkgs=(git python gnupg pkgconf gcc curl jq ca-certificates)
  elif command -v zypper >/dev/null 2>&1; then
    pm=zypper; pkgs=(git python3 python3-devel gpg2 pkg-config gcc glibc-devel curl jq ca-certificates)
  else
    die "Unknown package manager. Install these yourself and re-run: $missing"
  fi
  [ "$USE_TOR" -eq 0 ] || pkgs+=(tor)  # same package name on all four
  for p in "${pkgs[@]}"; do
    pkg_installed "$pm" "$p" || new_pkgs+=("$p")
  done
  command -v sudo >/dev/null 2>&1 && sudo="sudo"
  say "Installing packages with $pm (you may be asked for your password)…"
  local rc=0
  case "$pm" in
    apt)    { $sudo apt-get update && $sudo apt-get install -y --no-install-recommends "${pkgs[@]}"; } || rc=$? ;;
    dnf)    $sudo dnf install -y "${pkgs[@]}" || rc=$? ;;
    pacman) $sudo pacman -Sy --needed --noconfirm "${pkgs[@]}" || rc=$? ;;
    zypper) $sudo zypper --non-interactive install "${pkgs[@]}" || rc=$? ;;
  esac
  if [ "$rc" -ne 0 ]; then
    die "Package install failed (exit $rc). Run ./install/linux/init.sh from a terminal so sudo can ask for your password, or install these yourself and re-run: $missing"
  fi
  for p in ${new_pkgs[@]+"${new_pkgs[@]}"}; do
    if pkg_installed "$pm" "$p" && ! grep -qx "$pm $p" "$PKG_MANIFEST" 2>/dev/null; then
      echo "$pm $p" >> "$PKG_MANIFEST"
    fi
  done
  [ ${#new_pkgs[@]} -eq 0 ] || say "Recorded installed packages in $(basename "$PKG_MANIFEST") (used by clean.sh)."
  missing="$(missing_tools)"
  [ -z "$missing" ] || die "Still missing after install: $missing"
}

if [ "$SKIP_SYSTEM" -eq 0 ]; then
  install_system_packages
else
  python_ok || die "python3 >= 3.$MIN_PY_MINOR is required."
fi

# ---------------------------------------------------------------- python env
STAMP="$VENV/.bsx-install-stamp"
want_stamp="$(cat "$REPO_DIR/requirements.txt" "$REPO_DIR/pyproject.toml" | sha256sum | cut -d' ' -f1)"
if [ ! -x "$VENV/bin/python" ]; then
  say "Creating Python environment in $VENV"
  python3 -m venv "$VENV"
fi
if [ "$(cat "$STAMP" 2>/dev/null || true)" != "$want_stamp" ]; then
  say "Installing Python dependencies (first run takes a few minutes)…"
  "$VENV/bin/python" -m pip install --quiet --upgrade pip
  "$VENV/bin/python" -m pip install --progress-bar on --require-hashes -r "$REPO_DIR/requirements.txt"
  "$VENV/bin/python" -m pip install --quiet --no-deps -e "$REPO_DIR"
  echo "$want_stamp" > "$STAMP"
else
  say "Python dependencies: up to date."
fi
PY="$VENV/bin/python"

open_url() {
  [ "$OPEN_BROWSER" -eq 1 ] || return 0
  if [ -n "${WSL_DISTRO_NAME:-}" ]; then  # WSL: open the Windows browser
    local exp
    exp="$(command -v wslview || command -v explorer.exe || echo /mnt/c/Windows/explorer.exe)"
    [ -x "$exp" ] && setsid "$exp" "$1" >/dev/null 2>&1 < /dev/null &
    return 0
  fi
  if command -v xdg-open >/dev/null 2>&1; then
    setsid xdg-open "$1" >/dev/null 2>&1 < /dev/null &
  fi
}

# Always print the link last: opening a browser doesn't work the same everywhere.
print_link() {
  local rule="========================================================================"
  printf '\n%s\n  %s\n\n%s\n\n' "$rule" "$1" "$2"
  shift 2
  local note
  for note in "$@"; do printf '  %s\n' "$note"; done
  printf '%s\n\n' "$rule"
}

# ---------------------------------------------------------------- first-run setup
if [ ! -f "$DATADIR/basicswap.json" ]; then
  say "No PeerSwap install in $DATADIR, starting first-time setup."
  setup_args=(--datadir="$DATADIR" --port="$SETUP_PORT")
  [ "$OPEN_BROWSER" -eq 1 ] || setup_args+=(--no-browser)
  [ "$USE_TOR" -eq 1 ] || setup_args+=(--no-tor)
  cd "$REPO_DIR"
  exec "$PY" -u -m basicswap.bin.first_run "${setup_args[@]}" ${PREPARE_ARGS[@]+"${PREPARE_ARGS[@]}"}
fi

# ---------------------------------------------------------------- normal start
[ ${#PREPARE_ARGS[@]} -eq 0 ] || warn "--prepare-arg only applies to first-time setup; ignored."
ui_url="$("$PY" - "$DATADIR" <<'EOF'
import json, os, sys
s = json.load(open(os.path.join(sys.argv[1], "basicswap.json")))
h = s.get("htmlhost", "127.0.0.1")
print("http://{}:{}/".format("127.0.0.1" if h in ("0.0.0.0", "::", "") else h, s.get("htmlport", 12700)))
EOF
)"

if curl -fsS -o /dev/null --max-time 3 "$ui_url" 2>/dev/null; then
  open_url "$ui_url"
  print_link "PeerSwap is already running. Open it here:" "$ui_url"
  exit 0
fi

# PeerSwap's own Tor (only if this install uses Tor): it must be up first, as
# PeerSwap and its coin daemons connect through it.
cd "$REPO_DIR"
"$PY" -m basicswap.bin.tor_launcher --datadir="$DATADIR" \
  || die "Tor didn't start, see above. PeerSwap needs it because this install routes through Tor (Settings -> Tor turns it off)."

say "Starting PeerSwap…"
setsid "$PY" -m basicswap.bin.run --datadir="$DATADIR" >> "$DATADIR/run-console.log" 2>&1 < /dev/null &
run_pid=$!
for _ in $(seq 1 150); do
  if curl -fsS -o /dev/null --max-time 3 "$ui_url" 2>/dev/null; then
    open_url "$ui_url"
    print_link "PeerSwap is running. Open it here:" "$ui_url" \
      "Logs: $DATADIR/run-console.log (pid $run_pid)" \
      "Stop it from Settings → Shutdown; start it again with ./install/linux/init.sh"
    exit 0
  fi
  kill -0 "$run_pid" 2>/dev/null || die "PeerSwap exited during startup. See $DATADIR/run-console.log"
  sleep 2
done
die "PeerSwap did not answer at $ui_url. See $DATADIR/run-console.log"
