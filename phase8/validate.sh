#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase7j/validate.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase8/tests -v
echo 'Phase 8A static validation passed; run native ADC simulation separately on CM5.'
