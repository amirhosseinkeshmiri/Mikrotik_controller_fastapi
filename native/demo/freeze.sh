#!/usr/bin/env bash
set -euo pipefail
python -m PyInstaller --clean --noconfirm --onedir --windowed --name HotSpotManager --add-data 'hotspot.ico:.' --add-data 'fonts:fonts' --collect-all tzdata --hidden-import keyring.backends.SecretService --collect-all secretstorage --collect-all jeepney desktop.py
