#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase7g/validate.sh
bash -n phase7h/repair.sh
bash -n phase7h/repair-size.sh
bash -n phase7h/repair-download.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase7h/tests -v
echo 'Phase 7H local validation passed; actual Configurator build and user export audit require CM5 tests.'
