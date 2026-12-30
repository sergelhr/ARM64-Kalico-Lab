#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase7e/validate.sh
bash -n phase7g/repair.sh
bash -n phase7g/files/ratos-kalico-protocol-review
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase7g/tests -v
echo 'Phase 7G local validation passed. Native physical transport and UI build require CM5 tests.'
