#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pastebox.setup_config

mkdir -p data/active data/archive data/tmp
chmod 700 data data/active data/archive data/tmp

echo
echo "Setup complete. Review pastebox.cfg and systemd/*.generated."
echo "The setup script does not install or enable systemd units."
