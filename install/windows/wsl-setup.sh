#!/usr/bin/env bash
# Runs inside WSL, called by install/windows/install.ps1: puts a copy of
# PeerSwap in the Linux filesystem, where it runs much faster than from /mnt/c
# and keeps Linux line endings and file permissions.
#
# Usage: wsl-setup.sh SOURCE DEST
#   SOURCE  the PeerSwap folder on the Windows side, as a Linux path (/mnt/c/...)
#   DEST    where to put PeerSwap in Linux (e.g. ~/peerswap)
#
# A git checkout is cloned (so the About tab's updates keep working); a plain
# folder, such as an extracted zip, is copied. An existing DEST is left alone.

set -euo pipefail

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

[ $# -eq 2 ] || die "Usage: wsl-setup.sh SOURCE DEST"
SRC="${1%/}"
DEST="${2/#\~/$HOME}"
DEST="${DEST%/}"

[ "$(id -u)" -ne 0 ] || die "WSL is logged in as root. Create a normal user for PeerSwap (see the Windows section of README.md)."
[ -f "$SRC/install/linux/init.sh" ] || die "$SRC doesn't look like a PeerSwap folder (no install/linux/init.sh)."

if [ -f "$DEST/install/linux/init.sh" ]; then
  say "PeerSwap is already in $DEST; leaving it as it is."
  exit 0
fi
[ ! -e "$DEST" ] || [ -z "$(ls -A "$DEST" 2>/dev/null)" ] \
  || die "$DEST exists and isn't a PeerSwap folder. Move it away or pass a different -LinuxDir."

if [ -d "$SRC/.git" ]; then
  if ! command -v git >/dev/null 2>&1; then
    say "Installing git (you may be asked for your Linux password)…"
    sudo apt-get update -qq && sudo apt-get install -y -qq git
  fi
  say "Copying PeerSwap into $DEST (git clone)…"
  # The Windows-side checkout belongs to a Windows user; trust it for this read.
  git -c "safe.directory=$SRC" -c "safe.directory=$SRC/.git" clone --quiet --no-hardlinks "$SRC" "$DEST"
  origin="$(git -c "safe.directory=$SRC" -C "$SRC" remote get-url origin 2>/dev/null || true)"
  branch="$(git -c "safe.directory=$SRC" -C "$SRC" symbolic-ref --quiet --short HEAD 2>/dev/null || true)"
  if [ -n "$origin" ]; then
    git -C "$DEST" remote set-url origin "$origin"
    say "Updates will come from $origin"
  fi
  if [ -n "$branch" ] && [ "$(git -C "$DEST" symbolic-ref --short HEAD)" != "$branch" ]; then
    git -C "$DEST" checkout --quiet "$branch"
  fi
else
  say "Copying PeerSwap into $DEST…"
  mkdir -p "$DEST"
  tar -C "$SRC" --exclude=./.venv --exclude=./.git -cf - . | tar -C "$DEST" -xf -
  # Windows tools can leave CRLF line endings, which bash can't run.
  find "$DEST" -name '*.sh' -type f -exec sed -i 's/\r$//' {} +
  echo "Note: copied without git, so About -> Check for updates can't apply updates." >&2
fi
chmod +x "$DEST"/install/linux/*.sh
say "PeerSwap is in $DEST"
