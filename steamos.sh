#!/usr/bin/env bash
# One-step build + install for SteamOS (Steam Deck, Legion Go S, ...) and other x86-64 Linux.
# Python packages stay inside this folder: no sudo, no pacman, no system changes.
#   ./steamos.sh               build and install Mode 1
#   ./steamos.sh --mode 2      switch mode
#   ./steamos.sh --uninstall   remove the mod
# Everything else is passed on to build_pinyin_subs.py. --dry-run installs nothing.
set -euo pipefail
root="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"

die() { echo "[ERROR] $*" >&2; exit 1; }
[[ "$(uname -s)-$(uname -m)" == Linux-x86_64 ]] || die "This script is for x86-64 Linux / SteamOS."
[[ $EUID -ne 0 ]] || die "Run this as your normal user, not with sudo."
command -v python3 >/dev/null || die "Missing required tool: python3"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || die "Python 3.9+ is required."

# .ready is written last, so an interrupted setup is simply redone.
if ! cmp -s "$root/requirements.txt" "$root/.venv/.ready" || ! "$root/.venv/bin/python" -c '' 2>/dev/null; then
    echo "[SETUP] Python packages"
    rm -rf "$root/.venv"
    python3 -m venv "$root/.venv" || die "Could not create a Python virtual environment."
    "$root/.venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$root/requirements.txt"
    cp "$root/requirements.txt" "$root/.venv/.ready"
fi

action=(--install)
for arg in "$@"; do
    [[ "$arg" != --uninstall ]] || action=()
done
exec "$root/.venv/bin/python" "$root/build_pinyin_subs.py" ${action[@]+"${action[@]}"} "$@"
